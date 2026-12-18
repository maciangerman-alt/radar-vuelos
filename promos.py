"""Promos de vuelos a Brasil desde el RSS de Promociones Aéreas.

Lee el feed (hecho para consultarse seguido), se queda con los posts de VUELOS
a Brasil y avisa cuando aparece uno nuevo cuyo precio + el tramo
Tucumán⇄Aeroparque da un total <= PRECIO_OBJETIVO (US$400).
"""
from __future__ import annotations

import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import config as C

FEED = "https://promociones-aereas.com.ar/feed"

BRASIL = ["brasil", "florian", "floripa", "río", "rio de janeiro", "salvador", "maceió", "maceio",
          "porto seguro", "natal", "recife", "fortaleza", "camboriú", "camboriu", "navegantes",
          "porto alegre", "foz", "san pablo", "são paulo", "sao paulo", "búzios", "buzios",
          "arraial", "porto de galinhas", "joão pessoa", "joao pessoa", "bombinhas", "garopaba"]
# Sufijos de las URLs del blog: -rt-p / -ow-p son vuelos; -pa-p paquetes; -ho-p hoteles.
ES_VUELO = re.compile(r"-(rt|ow)-p(-\d+)?\.html$")


def leer_feed() -> list[dict]:
    req = urllib.request.Request(FEED, headers={"User-Agent": "radar-vuelos (bot personal; RSS)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raiz = ET.fromstring(r.read())
    posts = []
    for it in raiz.iter("item"):
        titulo = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        try:
            fecha = parsedate_to_datetime(it.findtext("pubDate")).isoformat(timespec="minutes")
        except Exception:
            fecha = ""
        posts.append({"titulo": titulo, "link": link, "fecha": fecha})
    return posts


def es_vuelo_brasil(p: dict) -> bool:
    t = p["titulo"].lower()
    return bool(ES_VUELO.search(p["link"])) and any(b in t for b in BRASIL)


def precio_usd(titulo: str) -> float | None:
    m = re.search(r"U\$[DS]\s*([\d.]+)", titulo, re.I)
    return float(m.group(1).replace(".", "")) if m else None


def revisar(estado: dict, mejor_ref: float | None) -> tuple[list[dict], list[dict]]:
    """Devuelve (promos_brasil_actuales, promos_nuevas_para_avisar)."""
    try:
        posts = leer_feed()
    except Exception as e:
        print(f"! No pude leer el feed de Promociones Aéreas: {e}")
        return [], []
    brasil = []
    for p in posts:
        if es_vuelo_brasil(p):
            p["precio"] = precio_usd(p["titulo"])
            brasil.append(p)

    vistas = estado.setdefault("promos_vistas", None)
    primera_vez = vistas is None
    vistas = set(vistas or [])
    nuevas = [p for p in brasil if p["link"] not in vistas]
    estado["promos_vistas"] = sorted(vistas | {p["link"] for p in posts})[-300:]

    if primera_vez:  # la primera vez solo aprende lo que ya estaba publicado
        print(f"Promos: {len(brasil)} vuelos a Brasil en el feed (primera lectura, no aviso).")
        return brasil, []
    # Avisa si la promo + el tramo Tucumán⇄Aeroparque entra en el objetivo.
    tope = C.PRECIO_OBJETIVO - C.TRAMO_NACIONAL_ESTIMADO
    avisar = [p for p in nuevas if p["precio"] and p["precio"] <= tope]
    print(f"Promos: {len(brasil)} a Brasil, {len(nuevas)} nuevas, {len(avisar)} para avisar "
          f"(tope US${tope:.0f}; referencia Google US${mejor_ref or 0:.0f}).")
    return brasil, avisar
