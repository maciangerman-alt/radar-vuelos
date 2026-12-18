"""Configuración del Radar de vuelos a Brasil. Tocá acá, no en radar.py."""
from datetime import date

# Ventanas de salida (inclusive). Fechas flexibles: manda el precio.
VENTANAS = [
    (date(2027, 1, 3), date(2027, 4, 30)),   # todo el verano y otoño, sin huecos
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
MAX_BUSQUEDAS = 15          # una tanda cada 45 min: ritmo tranquilo para Google
PAUSA_SEG = (2.0, 4.5)

# Cuántas veces por corrida se re-chequean las mejores opciones ya vistas.
RECHEQUEOS = 3

# Para combinaciones por Buenos Aires: se cotiza TUC<->hub saliendo
# el día anterior al vuelo internacional (pasajes separados = colchón).
DIAS_COLCHON = 1
# Los vuelos Tucumán–Buenos Aires llegan a Aeroparque; si el internacional sale
# de Ezeiza, se avisa del cambio de aeropuerto.
AEROPUERTO_NACIONAL = "AEP"

# Si todavía no se cotizó el tramo nacional, se estima con esto (US$).
TRAMO_NACIONAL_ESTIMADO = 110.0

# --- Criterio de aviso ---
# Avisa cuando el TOTAL por persona desde Tucumán (internacional + tramo
# Tucumán⇄Aeroparque si sale de Buenos Aires) es de US$400 o menos.
PRECIO_OBJETIVO = 400.0
# Anti-spam: la misma combinación (ruta + fechas) se vuelve a avisar solo si
# bajó al menos 3%; y entre un aviso y otro pasan 6 horas, salvo que el nuevo
# sea al menos 5% más barato que el último avisado.
REAVISO_MISMA_COMBINACION = 0.03
PAUSA_ENTRE_AVISOS_HORAS = 6
REAVISO_SI_MAS_BARATO = 0.05
# Solo para mostrar "X% abajo del mercado" (mediana de los últimos 7 días).
VENTANA_MERCADO_DIAS = 7
MIN_OBSERVACIONES = 0         # se mantiene por compatibilidad con la página

# Si varias vueltas seguidas no traen ni un precio, avisa que el radar se rompió.
VUELTAS_SIN_PRECIO_PARA_AVISAR = 6   # ~4,5 horas
