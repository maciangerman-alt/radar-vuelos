"""Google Flights con un navegador de verdad (Playwright).

Desde el 16/12/2026 Google exige un token antibots (BotGuard) que solo genera
un navegador ejecutando su JavaScript: el HTML ya no trae los vuelos y la
llamada interna sin token vuelve vacía. Por eso fast-flights dejó de andar.
Acá abrimos la búsqueda en Chrome headless y leemos los precios de la página.
"""
from __future__ import annotations

import re
from base64 import b64encode
from collections import Counter

RE_PRECIO = re.compile(r"From ([\d,]+) US dollars round trip total")
RE_AEROLINEA = re.compile(r"(Nonstop|\d+ stops?) flight with ([^.]+?)\.")
RE_NIVEL = re.compile(r"Prices are currently (low|typical|high)")
RE_MAS_BARATO = re.compile(r"Cheapest\s*from \$([\d,]+)")


# --------------------------------------------------------------- URL (tfs)
def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _campo(num: int, valor: bytes) -> bytes:  # campo protobuf tipo "bytes"
    return _varint(num << 3 | 2) + _varint(len(valor)) + valor


def _tramo(fecha: str, desde: str, hasta: str) -> bytes:
    return (_campo(2, fecha.encode())
            + _campo(13, _campo(2, desde.encode()))
            + _campo(14, _campo(2, hasta.encode())))


def url_busqueda(origen: str, destino: str, ida: str, vuelta: str) -> str:
    """URL de Google Flights ida y vuelta, 1 adulto, turista, en USD."""
    info = (_campo(3, _tramo(ida, origen, destino))
            + _campo(3, _tramo(vuelta, destino, origen))
            + bytes([0x42, 0x01, 0x01])   # 1 pasajero adulto
            + bytes([0x48, 0x01])   # clase turista
            + bytes([0x98, 0x01, 0x01]))  # ida y vuelta
    tfs = b64encode(info).decode()
    return f"https://www.google.com/travel/flights/search?tfs={tfs}&tfu=EgYIABAAGAA&hl=en&curr=USD"


def url_texto(origen: str, destino: str, ida: str, vuelta: str) -> str:
    """Respaldo: búsqueda en lenguaje natural (Google la entiende igual)."""
    from urllib.parse import quote
    q = f"Flights from {origen} to {destino} on {ida} through {vuelta} round trip"
    return f"https://www.google.com/travel/flights?q={quote(q)}&hl=en&curr=USD"


# --------------------------------------------------------------- navegador
class Navegador:
    """Un solo Chrome para toda la corrida (más rápido y menos sospechoso)."""

    def __init__(self) -> None:
        self.fallos: Counter = Counter()
        self.diagnostico: str = ""
        self._pw = self._browser = self._ctx = None

    def __enter__(self) -> "Navegador":
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        args = ["--disable-blink-features=AutomationControlled", "--lang=en-US"]
        try:  # Chrome real del runner: lo detectan menos que Chromium
            self._browser = self._pw.chromium.launch(channel="chrome", headless=True, args=args)
        except Exception:
            self._browser = self._pw.chromium.launch(headless=True, args=args)
        self._ctx = self._browser.new_context(
            locale="en-US", timezone_id="America/Argentina/Buenos_Aires",
            viewport={"width": 1366, "height": 900})
        # Sin imágenes ni fuentes: carga más rápido.
        self._ctx.route("**/*", lambda r: r.abort()
                        if r.request.resource_type in ("image", "font", "media") else r.continue_())
        return self

    def __exit__(self, *exc) -> None:
        for cerrar in (self._ctx, self._browser):
            try:
                cerrar and cerrar.close()
            except Exception:
                pass
        if self._pw:
            self._pw.stop()

    def _falla(self, motivo: str, detalle: str = "") -> None:
        self.fallos[motivo] += 1
        if not self.diagnostico:
            self.diagnostico = f"{motivo}: {detalle}"[:300]
        print(f"   ! {motivo} {detalle[:120]}")

    def buscar(self, origen: str, destino: str, ida: str, vuelta: str) -> dict | None:
        """Precio más barato ida y vuelta. None si no hay o si falla.
        Prueba la URL exacta (tfs) y, si Google muestra la portada, la de texto."""
        for armar in (url_busqueda, url_texto):
            r = self._buscar_url(armar(origen, destino, ida, vuelta))
            if r != "portada":
                return r
        self._falla("portada", "Google mostró la portada en vez de resultados")
        return None

    def _buscar_url(self, url: str):
        page = self._ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if "/sorry/" in page.url:
                self._falla("captcha", page.url)
                return None
            if "consent." in page.url:
                for texto in ("Reject all", "Accept all"):
                    try:
                        page.get_by_role("button", name=texto).first.click(timeout=4000)
                        break
                    except Exception:
                        pass
            try:
                page.wait_for_function(
                    """() => document.querySelector('[aria-label*="US dollars round trip total"]')
                          || /No results|There are no|no flights/i.test(document.body.innerText)""",
                    timeout=30_000)
            except Exception:
                titulo = page.title()
                if titulo.startswith("Find Cheap Flights") or titulo == "Google Flights":
                    return "portada"
                self._falla("sin_resultados_timeout", titulo)
                return None
            page.wait_for_timeout(1500)  # que terminen de cargar "otros vuelos"
            etiquetas = page.eval_on_selector_all(
                '[aria-label*="US dollars round trip total"]',
                "els => els.map(e => e.getAttribute('aria-label'))")
            texto = page.inner_text("body")
        except Exception as e:
            self._falla("error_navegador", f"{type(e).__name__}: {e}")
            return None
        finally:
            page.close()

        mejor = None
        for et in etiquetas:
            m = RE_PRECIO.search(et)
            if not m:
                continue
            precio = float(m.group(1).replace(",", ""))
            if mejor is None or precio < mejor["precio"]:
                a = RE_AEROLINEA.search(et)
                escalas = None
                if a:
                    escalas = 0 if a.group(1) == "Nonstop" else int(a.group(1).split()[0])
                mejor = {"precio": precio, "moneda": "$",
                         "aerolinea": a.group(2).strip() if a else "",
                         "escalas": escalas}
        if not mejor:
            self.fallos["sin_vuelos"] += 1  # búsqueda válida, ruta sin vuelos
            return None
        mb = RE_MAS_BARATO.search(texto)  # control: "Cheapest from $X"
        if mb and float(mb.group(1).replace(",", "")) < mejor["precio"]:
            mejor.update(precio=float(mb.group(1).replace(",", "")), aerolinea="", escalas=None)
        n = RE_NIVEL.search(texto)
        mejor["nivel"] = n.group(1) if n else ""
        return mejor
