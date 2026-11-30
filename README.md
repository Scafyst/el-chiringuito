# Cooper's Bets · apuestas 3D con salas online

13 modos (queso, caballos con vallas, boxeo, Fórmula, patos, sumo, rueda, fútbol 4×4, baloncesto 3×3, camareros, balonmano 5×5, pádel 2×2, canicas). Un jugador crea una sala,
Las salas pueden jugar con monedas o con tragos (apuestas de 1 a 5: quien pierde bebe, quien gana reparte; el anfitrión lo cambia con el botón de la barra de sala).
comparte el enlace `?sala=ABCD` y los amigos se unen y apuestan cada uno desde su navegador.

## Cómo funciona
- **Sin websockets** (Vercel es serverless): cada navegador consulta `/api/rooms/<código>` cada 0,8 s.
- **Simulación determinista**: la sala guarda una *semilla*; todos los navegadores simulan la misma carrera
  con esa semilla y ven lo mismo. El servidor solo guarda jugadores, apuestas, modo, semilla y hora de salida.
- El **anfitrión** (👑) elige modo, pulsa EMPEZAR y envía el ganador al final; el servidor liquida las monedas.
  Si el anfitrión se desconecta, otro jugador pasa a serlo.
- Las salas caducan a las 6 h. Máx. 8 jugadores.

## Desplegar en Vercel
1. Sube esta carpeta a un repo de GitHub e impórtalo en Vercel (o `vercel` desde la carpeta).
2. En el proyecto: **Storage → Marketplace → Upstash Redis** (plan gratis) y conéctalo. Añade las variables
   `KV_REST_API_URL` y `KV_REST_API_TOKEN` (la integración las crea sola).
3. Deploy. `public/index.html` es el lobby y el juego en un solo archivo, `api/index.py` el API Flask, `vercel.json` redirige `/api/*`.

## Desarrollo local
```
pip install flask upstash-redis
FLASK_APP=api/index.py flask run -p 5055   # usa memoria si no hay variables de Redis
```
Sirve `public/index.html` con cualquier servidor estático que haga proxy de `/api` a Flask (o usa `vercel dev`).

## Limitaciones conocidas
- Es un juego entre amigos: el servidor se fía del ganador que envía el anfitrión.
- Navegadores distintos podrían diferir en el último decimal de `Math.exp/pow` y, muy rara vez, ver
  resultados distintos; las monedas siempre salen del servidor.
