"""Radar de vuelos a Brasil — barre Google Flights y avisa cuando el total baja de US$400.

Corre en GitHub Actions cada 45 minutos. Busca con un Chrome headless (ver
gflights.py), guarda el historial en data/ y abre un Issue (notificación en la
app de GitHub) cuando el total por persona desde Tucumán es <= PRECIO_OBJETIVO.
Si deja de traer precios varias vueltas seguidas, también avisa.
"""
from __future__ import annotations

import json
import os
import random
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import config as C
import promos
from gflights import Navegador

DATA = Path(__file__).parent / "data"
HIST = DATA / "historial.json"
ESTADO = DATA / "estado.json"
RESUMEN = DATA / "resumen.md"
ULTIMA = DATA / "ultima.json"
ALERTAS = DATA / "alertas.json"
PROMOS = DATA / "promos.json"

AHORA = datetime.now(timezone.utc)


# ---------------------------------------------------------------- utilidades
def cargar(path: Path, defecto):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def guardar(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def link_google(origen: str, destino: str, ida: str, vuelta: str) -> str:
    q = f"Flights from {origen} to {destino} on {ida} through {vuelta}"
    return "https://www.google.com/travel/flights?q=" + urllib.parse.quote(q)


NAV: Navegador | None = None  # se abre en main()


def buscar_ida_vuelta(origen: str, destino: str, ida: date, vuelta: date) -> dict | None:
    """Precio más barato ida y vuelta para esas fechas (US$). None si falla."""
    return NAV.buscar(origen, destino, ida.isoformat(), vuelta.isoformat())


# ------------------------------------------------------------ plan de barrido
def candidatos() -> list[dict]:
    salidas = []
    for desde, hasta in C.VENTANAS:
        d = desde
        while d <= hasta:
            salidas.append(d)
            d += timedelta(days=C.PASO_DIAS)
    rutas = [(C.ORIGEN, dst, None) for dst in C.DESTINOS]
    rutas += [(hub, dst, hub) for hub in C.HUBS for dst in C.DESTINOS]
    out = []
    for ida in salidas:
        for noches in C.ESTADIAS:
            for org, dst, hub in rutas:
                out.append({"origen": org, "destino": dst, "hub": hub,
                            "ida": ida.isoformat(),
                            "vuelta": (ida + timedelta(days=noches)).isoformat()})
    random.Random(42).shuffle(out)  # orden fijo pero mezclado: cubre todo parejo
    return out


def clave(c: dict) -> str:
    return f'{c["origen"]}-{c["destino"]}|{c["ida"]}|{c["vuelta"]}'


# ------------------------------------------------------------------ principal
def main() -> int:
    hist = cargar(HIST, [])
    estado = cargar(ESTADO, {"cursor": 0, "nacionales": {}, "ultimo_aviso": None})
    plan = candidatos()
    hoy = date.today().isoformat()

    # 1) Re-chequear las mejores ya vistas (siguen vivas, aún con fecha futura).
    vivos = {}
    for h in hist:
        if h["ida"] > hoy:
            k = clave(h)
            if k not in vivos or h["total"] < vivos[k]["total"]:
                vivos[k] = h
    top = sorted(vivos.values(), key=lambda h: h["total"])[: C.RECHEQUEOS]
    cola = [{k: h[k] for k in ("origen", "destino", "hub", "ida", "vuelta")} for h in top]

    # 2) Porción nueva del barrido rotativo.
    n = C.MAX_BUSQUEDAS - len(cola)
    cur = estado["cursor"] % len(plan)
    cola += (plan[cur:] + plan[:cur])[:n]
    estado["cursor"] = (cur + n) % len(plan)
    print(f"Plan total: {len(plan)} combinaciones. Esta corrida: {len(cola)} (cursor {cur}).")

    global NAV
    nuevos = []
    fallos, diagnostico = {}, ""
    try:
        with Navegador() as NAV:
            for i, c in enumerate(cola, 1):
                if c["ida"] <= hoy:
                    continue
                ida, vuelta = date.fromisoformat(c["ida"]), date.fromisoformat(c["vuelta"])
                r = buscar_ida_vuelta(c["origen"], c["destino"], ida, vuelta)
                time.sleep(random.uniform(*C.PAUSA_SEG))
                if not r:
                    continue
                total, nacional, nac_estimado = r["precio"], 0.0, False
                if c["hub"]:
                    ida_nac = ida - timedelta(days=C.DIAS_COLCHON)
                    knac = f'{C.ORIGEN}-{C.AEROPUERTO_NACIONAL}|{ida_nac}|{vuelta}'
                    if knac not in estado["nacionales"]:
                        rn = buscar_ida_vuelta(C.ORIGEN, C.AEROPUERTO_NACIONAL, ida_nac, vuelta)
                        time.sleep(random.uniform(*C.PAUSA_SEG))
                        if rn:
                            estado["nacionales"][knac] = rn["precio"]
                    nacional = estado["nacionales"].get(knac)
                    if nacional is None:
                        nacional, nac_estimado = C.TRAMO_NACIONAL_ESTIMADO, True
                    total += nacional
                obs = {**c, **r, "nacional": nacional, "nacional_estimado": nac_estimado,
                       "total": round(total, 2), "visto": AHORA.isoformat(timespec="minutes")}
                nuevos.append(obs)
                print(f"{i:>3}. {clave(c)}  {r['moneda']}{r['precio']:.0f} "
                      f"+nac {nacional:.0f}  = {total:.0f}  [{r['nivel']}] {r['aerolinea']}")
            fallos, diagnostico = dict(NAV.fallos), NAV.diagnostico
    except Exception as e:  # no se pudo ni abrir el navegador
        fallos, diagnostico = {"navegador_no_abre": 1}, f"{type(e).__name__}: {e}"[:300]
        print(f"! No pude abrir el navegador: {diagnostico}")

    hist.extend(nuevos)
    # Mantener el historial liviano: 60 días.
    corte = (AHORA - timedelta(days=60)).isoformat()
    hist = [h for h in hist if h["visto"] >= corte]

    aviso = evaluar(hist, nuevos, estado)
    if aviso:
        notificar(aviso)
        alertas = cargar(ALERTAS, [])
        alertas.append({k: aviso[k] for k in ("origen", "destino", "hub", "ida", "vuelta",
                        "precio", "moneda", "aerolinea", "escalas", "nivel", "nacional",
                        "nacional_estimado", "total", "visto", "mediana")}
                       | {"objetivo": C.PRECIO_OBJETIVO,
                          "link": link_google(aviso["origen"], aviso["destino"],
                                              aviso["ida"], aviso["vuelta"])})
        guardar(ALERTAS, alertas[-50:])
        estado["ultimo_aviso"] = {"total": aviso["total"], "visto": aviso["visto"],
                                  "clave": clave(aviso)}
        estado.setdefault("avisados", {})[clave(aviso)] = aviso["total"]

    # Salud: si varias vueltas seguidas no traen precios, avisar una vez.
    estado["vueltas_sin_precio"] = 0 if nuevos else estado.get("vueltas_sin_precio", 0) + 1
    if nuevos and estado.get("falla_avisada"):
        estado["falla_avisada"] = False
        publicar("✅ Radar de vuelos: volvió a traer precios", "Todo en orden otra vez.")
    if (estado["vueltas_sin_precio"] >= C.VUELTAS_SIN_PRECIO_PARA_AVISAR
            and not estado.get("falla_avisada")):
        estado["falla_avisada"] = True
        detalle = f"{estado['vueltas_sin_precio']} vueltas seguidas sin precios. Fallos: {fallos}. {diagnostico}"
        publicar("⚠️ Radar de vuelos: dejó de traer precios", detalle)
        alertas = cargar(ALERTAS, [])
        alertas.append({"tipo": "falla", "detalle": detalle,
                        "visto": AHORA.isoformat(timespec="minutes")})
        guardar(ALERTAS, alertas[-50:])

    # Promos de Promociones Aéreas (RSS): avisa si una promo nueva a Brasil más el
    # tramo Tucumán⇄Aeroparque da un total <= PRECIO_OBJETIVO.
    desde7 = (AHORA - timedelta(days=C.VENTANA_MERCADO_DIAS)).isoformat()
    ref = min((h["precio"] for h in hist if h["hub"] and h["moneda"] == "$"
               and h["visto"] >= desde7), default=None)
    brasil, nuevas = promos.revisar(estado, ref)
    if brasil:
        guardar(PROMOS, brasil)
    for p in nuevas:
        notificar_promo(p, ref)
        alertas = cargar(ALERTAS, [])
        alertas.append({"tipo": "promo", "titulo": p["titulo"], "precio": p["precio"],
                        "link": p["link"], "referencia": ref,
                        "total_estimado": p["precio"] + C.TRAMO_NACIONAL_ESTIMADO,
                        "visto": AHORA.isoformat(timespec="minutes")})
        guardar(ALERTAS, alertas[-50:])

    guardar(HIST, hist)
    guardar(ESTADO, estado)
    escribir_resumen(hist, len(nuevos), len(cola))
    guardar(ULTIMA, {"hora": AHORA.isoformat(timespec="minutes"), "intentadas": len(cola),
                     "con_precio": len(nuevos), "aviso": bool(aviso),
                     "fallos": fallos, "diagnostico": diagnostico,
                     "objetivo": C.PRECIO_OBJETIVO,
                     "observaciones": len(hist), "aprendizaje": C.MIN_OBSERVACIONES,
                     "resultados": [{k: o[k] for k in ("origen", "destino", "hub", "ida",
                                    "vuelta", "precio", "nacional", "nacional_estimado",
                                    "total", "moneda", "aerolinea", "escalas", "nivel")}
                                   for o in sorted(nuevos, key=lambda o: o["total"])]})
    if not ALERTAS.exists():
        guardar(ALERTAS, [])
    print(f"Listo: {len(nuevos)} precios nuevos, historial {len(hist)}. Aviso: {bool(aviso)}")
    return 0


# ------------------------------------------------------------- criterio aviso
def evaluar(hist: list, nuevos: list, estado: dict) -> dict | None:
    """Avisa el más barato de esta vuelta si el total es <= PRECIO_OBJETIVO,
    con filtros anti-spam (ver config)."""
    avisados = estado.setdefault("avisados", {})
    ult = estado.get("ultimo_aviso")
    candidatos = sorted((h for h in nuevos if h["moneda"] == "$"
                         and h["total"] <= C.PRECIO_OBJETIVO), key=lambda h: h["total"])
    for h in candidatos:
        t, k = h["total"], clave(h)
        if k in avisados and t > avisados[k] * (1 - C.REAVISO_MISMA_COMBINACION):
            continue  # ya avisada a ese precio
        if ult and ult.get("visto"):
            horas = (AHORA - datetime.fromisoformat(ult["visto"])).total_seconds() / 3600
            if horas < C.PAUSA_ENTRE_AVISOS_HORAS and t > ult["total"] * (1 - C.REAVISO_SI_MAS_BARATO):
                print(f"Hay {t:.0f} <= {C.PRECIO_OBJETIVO:.0f} pero el último aviso fue hace "
                      f"{horas:.1f} h a {ult['total']:.0f}: espero.")
                return None
        desde = (AHORA - timedelta(days=C.VENTANA_MERCADO_DIAS)).isoformat()
        base = [x["total"] for x in hist if x["moneda"] == "$" and x["visto"] >= desde
                and x["destino"] == h["destino"]] or [t]
        mediana = statistics.median(base)
        print(f"AVISO: {k} total {t:.0f} <= {C.PRECIO_OBJETIVO:.0f} (mediana {mediana:.0f})")
        return {**h, "mediana": mediana}
    if nuevos:
        print(f"Mejor de la vuelta: {min(h['total'] for h in nuevos):.0f} "
              f"(objetivo {C.PRECIO_OBJETIVO:.0f})")
    return None


# --------------------------------------------------------------- notificación
def notificar(a: dict) -> None:
    m = a["moneda"]
    ida = date.fromisoformat(a["ida"]).strftime("%d/%m")
    vuelta = date.fromisoformat(a["vuelta"]).strftime("%d/%m")
    noches = (date.fromisoformat(a["vuelta"]) - date.fromisoformat(a["ida"])).days
    ahorro = 100 * (1 - a["total"] / a["mediana"])
    titulo = f'🚨 OFERTA: Tucumán → {a["destino"]} {ida}–{vuelta} · total {m}{a["total"]:.0f}'
    lineas = [
        f'**Total estimado desde Tucumán: {m}{a["total"]:.0f}** ({noches} noches)',
        "",
        f'- Internacional {a["origen"]} ⇄ {a["destino"]}: {m}{a["precio"]:.0f} ida y vuelta '
        f'({a["aerolinea"]}, escalas: {a["escalas"]}) — [ver en Google Flights]'
        f'({link_google(a["origen"], a["destino"], a["ida"], a["vuelta"])})',
    ]
    if a["hub"]:
        ida_nac = (date.fromisoformat(a["ida"]) - timedelta(days=C.DIAS_COLCHON)).isoformat()
        nac = C.AEROPUERTO_NACIONAL
        est = " (estimado, todavía sin cotizar)" if a.get("nacional_estimado") else ""
        lineas.append(f'- Tramo nacional TUC ⇄ {nac}: {m}{a["nacional"]:.0f}{est} '
                      f'(salís el día anterior) — [ver]({link_google("TUC", nac, ida_nac, a["vuelta"])})')
        extra = " y cambiás de aeropuerto (Aeroparque ⇄ Ezeiza)" if a["hub"] != nac else ""
        lineas.append(f"- Ojo: son pasajes separados{extra}.")
    lineas += [
        "",
        f'**Por qué avisa:** total de {m}{a["total"]:.0f}, por debajo de tu objetivo de '
        f'{m}{C.PRECIO_OBJETIVO:.0f}; {ahorro:.0f}% abajo de la mediana del destino '
        f'({m}{a["mediana"]:.0f}). Google marca el precio como: `{a["nivel"] or "s/d"}`.',
        "",
        "Precios de Google Flights al momento de la búsqueda; pueden cambiar. "
        "Para cuotas, compralo en JetSmart, Despegar o la aerolínea.",
    ]
    cuerpo = "\n".join(lineas)
    publicar(titulo, cuerpo)


def notificar_promo(p: dict, ref: float | None) -> None:
    titulo = f'🚨 PROMO Brasil: US${p["precio"]:.0f} · {p["titulo"][:90]}'
    cuerpo = "\n".join([
        f'**{p["titulo"]}**', "",
        f'- Precio publicado: **US${p["precio"]:.0f}** (desde Buenos Aires; sumá el tramo Tucumán ⇄ Aeroparque).',
        f'- Con el tramo Tucumán ⇄ Aeroparque (~US${C.TRAMO_NACIONAL_ESTIMADO:.0f}) te queda en '
        f'~US${p["precio"] + C.TRAMO_NACIONAL_ESTIMADO:.0f} por persona.',
        (f'- Lo más barato que vio el radar en Google Flights saliendo de Buenos Aires '
         f'(últimos 7 días): US${ref:.0f}.' if ref else "- El radar todavía no tiene referencia de Buenos Aires."),
        f'- Ver fechas y comprar: {p["link"]}', "",
        "Promos así vuelan en horas. Pagando en dólares te ahorrás la percepción RG 5617; en pesos, cuotas.",
    ])
    publicar(titulo, cuerpo)


def publicar(titulo: str, cuerpo: str) -> None:
    """Abre un Issue (push + mail de GitHub) y, si está configurado, manda Telegram."""
    print("\n" + titulo + "\n" + cuerpo)
    repo, token = os.getenv("GITHUB_REPOSITORY"), os.getenv("GITHUB_TOKEN")
    if repo and token:
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{repo}/issues",
                data=json.dumps({"title": titulo, "body": cuerpo, "labels": ["oferta"]}).encode(),
                headers={"Authorization": f"Bearer {token}",
                         "Accept": "application/vnd.github+json"}, method="POST")
            urllib.request.urlopen(req, timeout=20)
        except Exception as e:
            print(f"! No pude abrir el Issue: {e}")

    tg_token, tg_chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        try:
            data = urllib.parse.urlencode({"chat_id": tg_chat, "text": f"{titulo}\n\n{cuerpo}",
                                           "parse_mode": "Markdown",
                                           "disable_web_page_preview": "true"}).encode()
            urllib.request.urlopen(f"https://api.telegram.org/bot{tg_token}/sendMessage",
                                   data=data, timeout=20)
        except Exception as e:
            print(f"! No pude mandar Telegram: {e}")


# -------------------------------------------------------------------- resumen
def escribir_resumen(hist: list, nuevos: int, intentados: int) -> None:
    hoy = date.today().isoformat()
    vivos = {}
    for h in hist:
        if h["ida"] > hoy:
            k = clave(h)
            if k not in vivos or h["visto"] > vivos[k]["visto"]:
                vivos[k] = h  # último precio visto de cada combinación
    top = sorted(vivos.values(), key=lambda h: h["total"])[:15]
    filas = ["| # | Ruta | Fechas | Internac. | Nacional | **Total** | Nivel | Visto |",
             "|---|---|---|---|---|---|---|---|"]
    for i, h in enumerate(top, 1):
        nac = "—" if not h["hub"] else f'{h["nacional"]:.0f}{"*" if h["nacional_estimado"] else ""}'
        filas.append(
            f'| {i} | [{h["origen"]}→{h["destino"]}]({link_google(h["origen"], h["destino"], h["ida"], h["vuelta"])}) '
            f'| {h["ida"][5:]} → {h["vuelta"][5:]} | {h["moneda"]}{h["precio"]:.0f} | {nac} '
            f'| **{h["moneda"]}{h["total"]:.0f}** | {h["nivel"]} | {h["visto"][5:16]} |')
    txt = (f"# Radar de vuelos a Brasil\n\nÚltima corrida: {AHORA:%Y-%m-%d %H:%M} UTC · "
           f"{nuevos}/{intentados} búsquedas con precio · {len(hist)} precios en historial.\n\n"
           "## Las 15 más baratas desde Tucumán (precio total ida y vuelta)\n\n"
           + "\n".join(filas) + "\n\n*Nacional estimado (todavía sin cotizar).*\n")
    RESUMEN.write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
