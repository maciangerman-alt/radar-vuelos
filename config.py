"""Configuración del Radar de vuelos a Brasil. Tocá acá, no en radar.py."""
from datetime import date

# Ventanas de salida (inclusive). Fechas flexibles: manda el precio.
VENTANAS = [
    (date(2027, 1, 3), date(2027, 2, 28)),   # verano
    (date(2027, 3, 18), date(2027, 4, 30)),  # otoño (incluye Semana Santa 24-28/3)
]

# Duración del viaje en noches. Ideal 7-8, pero si 6 o 10 sale más barato, vale.
ESTADIAS = [6, 7, 8, 9, 10]

# Cada cuántos días se prueba una fecha de salida en el barrido.
PASO_DIAS = 2

ORIGEN = "TUC"

# Destinos en Brasil.
# Google Flights cubre todas las aerolíneas (JetSmart, Flybondi, Aerolíneas,
# Gol, LATAM, Azul, Copa...) incluidas combinaciones con escalas.
DESTINOS = ["FLN", "GIG", "GRU", "SSA", "MCZ", "REC", "NVT", "POA",
            "IGU", "BPS", "NAT", "FOR"]

# Hubs para combinar: Tucumán -> hub (pasaje aparte) -> Brasil.
HUBS = ["EZE", "AEP"]

# Búsquedas por corrida (para no quemar minutos ni que Google nos bloquee).
MAX_BUSQUEDAS = 18          # corre cada 10 min: pocas por vez
PAUSA_SEG = (2.0, 4.5)

# Cuántas veces por corrida se re-chequean las mejores opciones ya vistas.
RECHEQUEOS = 3

# Para combinaciones por Buenos Aires: se cotiza TUC<->hub saliendo
# el día anterior al vuelo internacional (pasajes separados = colchón).
DIAS_COLCHON = 1
# Los vuelos Tucumán–Buenos Aires llegan a Aeroparque; si el internacional sale
# de Ezeiza, se avisa del cambio de aeropuerto.
AEROPUERTO_NACIONAL = "AEP"

# Si todavía no se cotizó el tramo nacional, se estima con esto (misma moneda
# que devuelve Google; en los runners de GitHub suele ser USD).
TRAMO_NACIONAL_ESTIMADO = 110.0

# --- Criterio de aviso: solo ofertas excepcionales ---
MIN_OBSERVACIONES = 300       # aprendizaje (~3-4 horas de corridas): no avisa antes
MIN_POR_DESTINO = 20          # datos mínimos para comparar contra el mismo destino
FACTOR_MERCADO = 0.75         # total <= 75% de la mediana del mercado (7 días)
FACTOR_MERCADO_SIN_LOW = 0.65 # si Google no la marca "low", tiene que ser aún mejor
MEJORA_MINIMA = 0.03          # tiene que ganarle 3% al último aviso
VENTANA_MERCADO_DIAS = 7
