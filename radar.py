"""Radar de vuelos a Brasil — barre Google Flights y avisa solo con ofertas excepcionales.

Corre en GitHub Actions cada 3 horas. Guarda el historial en data/ y abre un
Issue (que te llega como notificación en la app de GitHub) cuando encuentra
una oferta que le gana claramente al mercado y es piso histórico.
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


def precio_a_numero(txt: str) -> tuple[float | None, str]:
    """'$1,234' -> (1234.0, '$'); 'ARS 450.000' -> (450000.0, 'ARS')."""
    if not txt:
        return None, ""
    moneda = re.sub(r"[\d.,\s]", "", txt).strip() or "?"
    digitos = re.sub(r"[^\d]", "", txt)
    return (float(digitos) if digitos else None), moneda


def link_google(origen: str, destino: str, ida: str, vuelta: str) -> str:
    q = f"Flights from {origen} to {destino} on {ida} through {vuelta}"
    return "https://www.google.com/travel/flights?q=" + urllib.parse.quote(q)


# ------------------------------------------------------------- Google Flights
def buscar_ida_vuelta(origen: str, destino: str, ida: date, vuelta: date) -> dict | None:
    """Precio más barato ida y vuelta para esas fechas. None si falla."""
    from fast_flights import FlightData, Passengers, get_flights

    legs = [
        FlightData(date=ida.isoformat(), from_airport=origen, to_airport=destino),
        FlightData(date=vuelta.isoformat(), from_airport=destino, to_airport=origen),
    ]
    kwargs = dict(flight_data=legs, trip="round-trip", seat="economy",
                  passengers=Passengers(adults=1))
    res = None
    for modo in ("common", "fallback"):
        try:
            res = get_flights(**kwargs, fetch_mode=modo)
            if res and getattr(res, "flights", None):
                break
        except TypeError:  # versión sin fetch_mode
            res = get_flights(**kwargs)
            break
        except Exception as e:  # bloqueos, cambios de HTML, etc.
            print(f"   ! {origen}-{destino} {ida} ({modo}): {type(e).__name__}: {str(e).splitlines()[0][:120]}")
            res = None
    if not res or not getattr(res, "flights", None):
        return None

    mejor = None
    for f in res.flights:
        valor, moneda = precio_a_numero(getattr(f, "price", ""))
        if valor and (mejor is None or valor < mejor["precio"]):
            mejor = {
                "precio": valor,
                "moneda": moneda,
                "aerolinea": getattr(f, "name", ""),
                "escalas": getattr(f, "stops", None),
            }
    if mejor:
        mejor["nivel"] = getattr(res, "current_price", "") or ""
    return mejor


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

    nuevos = []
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
                        "total", "visto", "mediana", "piso_previo")}
                       | {"link": link_google(aviso["origen"], aviso["destino"],
                                              aviso["ida"], aviso["vuelta"])})
        guardar(ALERTAS, alertas[-50:])
        estado["ultimo_aviso"] = {"total": aviso["total"], "visto": aviso["visto"],
                                  "clave": clave(aviso)}

    # Promos de Promociones Aéreas (RSS): avisa si una promo nueva a Brasil está
    # igual o más barata que el mejor internacional Buenos Aires⇄Brasil visto.
    ref = min((h["precio"] for h in hist if h["hub"] and h["moneda"] == "$"), default=None)
    brasil, nuevas = promos.revisar(estado, ref)
    if brasil:
        guardar(PROMOS, brasil)
    for p in nuevas:
        notificar_promo(p, ref)
        alertas = cargar(ALERTAS, [])
        alertas.append({"tipo": "promo", "titulo": p["titulo"], "precio": p["precio"],
                        "link": p["link"], "referencia": ref,
                        "visto": AHORA.isoformat(timespec="minutes")})
        guardar(ALERTAS, alertas[-50:])

    guardar(HIST, hist)
    guardar(ESTADO, estado)
    escribir_resumen(hist, len(nuevos), len(cola))
    guardar(ULTIMA, {"hora": AHORA.isoformat(timespec="minutes"), "intentadas": len(cola),
                     "con_precio": len(nuevos), "aviso": bool(aviso),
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
    if not nuevos:
        return None
    moneda = statistics.mode([h["moneda"] for h in hist])
    ids_nuevos = {id(h) for h in nuevos}
    mismos = [h for h in hist if h["moneda"] == moneda]
    previos = [h for h in mismos if id(h) not in ids_nuevos]
    if len(previos) < C.MIN_OBSERVACIONES:
        print(f"Aprendiendo el mercado: {len(previos)}/{C.MIN_OBSERVACIONES} precios previos.")
        return None
    minimo_previo = min(h["total"] for h in previos)

    mejor = min((h for h in nuevos if h["moneda"] == moneda and not h["nacional_estimado"]),
                key=lambda h: h["total"], default=None)
    if not mejor:
        return None
    # Mercado = lo que cuesta llegar a ESE destino desde Tucumán (directo o
    # combinado) en los últimos días. Si hay pocos datos, todo el mercado.
    desde = (AHORA - timedelta(days=C.VENTANA_MERCADO_DIAS)).isoformat()
    recientes = [h for h in mismos if h["visto"] >= desde] or mismos
    mismo_destino = [h["total"] for h in recientes if h["destino"] == mejor["destino"]]
    base = mismo_destino if len(mismo_destino) >= C.MIN_POR_DESTINO else [h["total"] for h in recientes]
    mediana = statistics.median(base)
    t = mejor["total"]
    es_piso = t < minimo_previo
    factor = C.FACTOR_MERCADO if mejor["nivel"] == "low" else C.FACTOR_MERCADO_SIN_LOW
    gana_mercado = t <= mediana * factor
    ult = estado.get("ultimo_aviso")
    mejora = (ult is None) or t <= ult["total"] * (1 - C.MEJORA_MINIMA)
    print(f"Mejor nuevo {t:.0f} | mediana mercado {mediana:.0f} | piso previo "
          f"{minimo_previo:.0f} | piso={es_piso} mercado={gana_mercado} mejora={mejora}")
    if es_piso and gana_mercado and mejora:
        return {**mejor, "mediana": mediana, "piso_previo": minimo_previo}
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
        lineas.append(f'- Tramo nacional TUC ⇄ {nac}: {m}{a["nacional"]:.0f} '
                      f'(salís el día anterior) — [ver]({link_google("TUC", nac, ida_nac, a["vuelta"])})')
        extra = " y cambiás de aeropuerto (Aeroparque ⇄ Ezeiza)" if a["hub"] != nac else ""
        lineas.append(f"- Ojo: son pasajes separados{extra}.")
    lineas += [
        "",
        f'**Por qué avisa:** {ahorro:.0f}% por debajo de la mediana del mercado '
        f'({m}{a["mediana"]:.0f}) y piso histórico del radar (antes: {m}{a["piso_previo"]:.0f}). '
        f'Google marca el precio como: `{a["nivel"] or "s/d"}`.',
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
        f'- Lo más barato que vio el radar en Google Flights saliendo de Buenos Aires: US${ref:.0f}.',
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
