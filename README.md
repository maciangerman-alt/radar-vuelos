# Radar de vuelos a Brasil 🛫🇧🇷

Bot que busca en Google Flights la forma **más barata** de ir de Tucumán a Brasil y volver, y avisa cuando el total por persona baja de **US$400**.

## Qué hace
- Corre solo cada 45 minutos, madrugada incluida (GitHub Actions).
- Busca con un Chrome headless (Playwright): desde el 16/12/2026 Google Flights no entrega precios sin un navegador real.
- Barre salidas del 3/1 al 30/4/2027, con estadías de 6 a 10 noches.
- Prueba vuelos directos desde Tucumán y combinaciones por Buenos Aires (Ezeiza y Aeroparque), sumando el tramo nacional TUC ⇄ Buenos Aires con un día de colchón.
- Destinos: Florianópolis, Río, San Pablo, Salvador, Maceió, Recife, Navegantes, Porto Alegre, Foz, Porto Seguro, Natal y Fortaleza.
- Guarda todo en `data/historial.json` y arma el ranking en [`data/resumen.md`](data/resumen.md).

## Cuándo avisa
Abre un **Issue** (te llega la notificación en la app de GitHub) y lo anota en `data/alertas.json` cuando:
- el **total por persona desde Tucumán** (internacional + tramo Tucumán ⇄ Aeroparque si sale de Buenos Aires) es de **US$400 o menos**;
- sin repetir: la misma ruta y fechas se vuelve a avisar solo si bajó 3% o más, y entre avisos pasan 6 horas salvo que el nuevo sea 5% más barato;
- una promo nueva de Promociones Aéreas a Brasil cuyo precio + ~US$110 del tramo nacional dé US$400 o menos.

Si pasa ~4,5 horas sin traer ni un precio, avisa que el radar se rompió (y avisa de nuevo cuando vuelve).

## Configuración
Todo se toca en `config.py` (fechas, destinos, estadías, umbrales).

Opcional: avisos por Telegram cargando los secrets `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID` en *Settings → Secrets and variables → Actions*.

Correr a mano: pestaña **Actions → Radar de vuelos → Run workflow**.

> Solo busca e informa. Nunca compra nada.
