# Radar de vuelos a Brasil 🛫🇧🇷

Bot que busca en Google Flights la forma **más barata** de ir de Tucumán a Brasil y volver, y avisa **solo** cuando aparece una oferta excepcional.

## Qué hace
- Corre solo cada 3 horas, madrugada incluida (GitHub Actions).
- Barre fechas de enero–febrero y marzo–abril 2027, con estadías de 6 a 10 noches.
- Prueba vuelos directos desde Tucumán y combinaciones por Buenos Aires (Ezeiza y Aeroparque), sumando el tramo nacional TUC ⇄ Buenos Aires con un día de colchón.
- Destinos: Florianópolis, Río, San Pablo, Salvador, Maceió, Recife, Navegantes y Porto Alegre.
- Guarda todo en `data/historial.json` y arma el ranking en [`data/resumen.md`](data/resumen.md).

## Cuándo avisa
Abre un **Issue** (te llega la notificación en la app de GitHub) solo si se cumplen las tres:
1. Es el precio total más bajo que vio el radar (piso histórico).
2. Está al menos 25% por debajo de la mediana del mercado de los últimos 7 días (35% si Google no lo marca como precio "bajo").
3. Le gana por 3% o más al último aviso.

Los primeros ~60 precios son de aprendizaje: hasta tenerlos, no avisa.

## Configuración
Todo se toca en `config.py` (fechas, destinos, estadías, umbrales).

Opcional: avisos por Telegram cargando los secrets `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID` en *Settings → Secrets and variables → Actions*.

Correr a mano: pestaña **Actions → Radar de vuelos → Run workflow**.

> Solo busca e informa. Nunca compra nada.
