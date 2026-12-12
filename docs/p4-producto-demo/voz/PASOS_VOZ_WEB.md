# Voz latina desde la web de ElevenLabs (opción B, gratis)

El plan gratis no deja usar las voces latinas por la API, pero **sí desde la página**.
Te toma unos 15 minutos.

## Paso a paso

1. Entra a **elevenlabs.io** con tu cuenta, menú **Voices → Explore** (la biblioteca).
2. Busca **«Alberto Rodríguez»** (hombre, narrador serio) o **«Tatiana Martin»** (mujer, calmada).
   Escucha las dos y elige una. Toca **«Add to my voices»**.
3. Ve a **Text to Speech**. Arriba elige esa voz y el modelo **Eleven Multilingual v2**.
4. En ajustes (el ícono de perillas): **Stability 45 %**, **Similarity 80 %**, **Style 25 %**, Speaker boost encendido.
5. Pega **solo el párrafo 1** de abajo → **Generate** → escúchalo → si te gusta, **descárgalo**.
   Haz lo mismo con los párrafos 2 al 7, **en orden** (uno por uno, no todo junto).
   Si uno sale raro (mala pronunciación), dale «Generate» otra vez: no cuesta mucho.
6. Pon los 7 archivos en esta carpeta (créala):
   `C:\Users\Usuario\Projects\4-DOTS-IA-\docs\p4-producto-demo\voz\audios_web\`
   **Renómbralos `p1.mp3` a `p7.mp3`** (así no se desordenan).
7. Avísame «ya están los audios». Yo los ubico en sus segundos, los ajusto y vuelvo a sacar el video.

Créditos que gasta: unos 1,600 caracteres de los 10,000 gratis del mes.
Recuerda: con el plan gratis el video debe decir **«Voz: elevenlabs.io»** en el cierre (yo lo pongo).

## Los 7 párrafos (copia cada uno tal cual)

**Párrafo 1**
Lucía pensó que una sola salida bastaría. El camión llegó, pero era demasiado chico: se fue con la mitad y volvió dos veces más. Cajas tiradas dejaban huecos mientras otras no cabían. Pasaron horas acomodando a la carrera; el reloj avanzaba, el costo subía y nadie sabía cuánto terminaría pagando.

**Párrafo 2**
Con Cotiza Carga, Lucía fotografía la mudanza. El agente reconoce objetos, revisa las imágenes y pregunta lo que falta. Calcula volumen y peso, recomienda camión y ayudantes, y estima un rango de precio. Lucía revisa la cotización, genera el PDF y pide el camión: todo listo para salir en un solo viaje.

**Párrafo 3**
Una foto clara de sala identifica sofá, televisor, mueble, escritorio y silla. La segunda muestra otro ángulo, sin duplicar objetos. En la cocina registra dos refrigeradoras y una cocina.

**Párrafo 4**
La foto del dormitorio está oscura y borrosa. El agente explica que no ve la mesa lateral y pide otra toma. Con la nueva imagen completa el inventario: cama y mesa lateral.

**Párrafo 5**
Hay seis cajas cerradas. El agente pregunta su contenido; no adivina. La persona confirma: ropa, dos; libros, dos; utensilios, una; varios, una. Calcula volumen y peso, recomienda camioneta de diez pies y un ayudante. Con tarifas de ejemplo, estima entre doscientos cincuenta y trescientos treinta dólares. Genera PDF, código de seguimiento y permite pedir el camión.

**Párrafo 6**
Un agente impulsa Cotiza Mudanza, pagado por la empresa; Flete para emprendedores; y Espacio de retorno, que conecta cargas con camiones que volverían vacíos.

**Párrafo 7**
Cotiza Carga. Una mudanza clara, desde la foto hasta el camino. Un proyecto de 4dotsIA.

---
Para Claude: `node generar_voz_elevenlabs.mjs --desde-carpeta audios_web` (quita silencios, acomoda cada párrafo en su segundo y copia a `video_v2/public/voz.mp3`, guardando la anterior).
