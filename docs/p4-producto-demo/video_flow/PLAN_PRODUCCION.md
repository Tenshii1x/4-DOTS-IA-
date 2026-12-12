# Producción · 12 de diciembre · Hora de Lima

**Meta de entrega a las 11:40, hora de Lima.** Andy opera las dos cuentas, graba la app y monta el video. Aprovechar las esperas de generación para preparar la demo. Cada plano 01–09 se hace de nuevo. Los clips A–E quedan exclusivamente como respaldo si se agotan los créditos utilizables.

| Hora | Trabajo de Andy |
|---|---|
| 08:20–08:35 | Preparar R y S en la app de Gemini con [Nano Banana](PROMPTS_NANOBANANA.md). Generar 01 y 09, verificar costes y animarlas en Flow. Si hay demora, usar los PNG locales. |
| 08:35–09:10 | Preparar los otros cuadros en Gemini siguiendo sus referencias. Animar 04 y los planos B según PLAN_CREDITOS. Durante las esperas, grabar la pantalla sin notificaciones, incluida una segunda pasada de resultados. |
| 09:10–09:35 | Revisar con CHECKLIST, resolver fallos prioritarios y generar C si alcanza. Producir voz intermedia por bloques. |
| 09:35–10:25 | Montar los 50 s de app, las nueve tomas y el logo. Si una cola se demora, montar primero su PNG. |
| 10:25–10:50 | Sustituir imágenes provisionales por tomas aprobadas, ajustar audio y exportar borrador. |
| 10:50–11:10 | Mostrar en celular sin introducción. Preguntar qué hizo la app, qué aclaró ella y cuánto pagaría. |
| 11:10–11:40 | Corregir, exportar, reproducir completo y preparar entrega. Reservar 20 minutos antes del mediodía. |

## Voz y actuación

**Usar Veo con diálogo sincronizado en F1 y F3.** La pregunta y la invitación necesitan contacto visual y boca sincronizada. Para 00:08–01:28, usar ElevenLabs con una voz disponible de registro medio grave, conversacional, cercana al timbre de F1. Escuchar juntas las dos transiciones antes de cerrar el montaje. No clonar voces. Silenciar las tomas de apoyo. Si F3 suena diferente, narrar el llamado con la misma voz intermedia sobre el PNG 09 y la marca. Si F1 falla dos veces, grabar a una integrante disponible o a Andy de frente, con polo terracota y luz lateral, diciendo ambas frases y leyendo el resto. Usar solo planos de apoyo sin otra cara reconocible en ese montaje.

## Fuentes verificadas

En Descargas, prefijo común `WhatsApp Video 2026-12-12 at `. Revisados por cuadros con FFmpeg. A–D duran unos 4 s cada uno y E dura 15 s.

| ID | Final del nombre | Selección |
|---|---|---|
| A | 1.08.13 AM.mp4 | Mira a cámara y sonríe con el teléfono. |
| B | 1.08.14 AM (1).mp4 | Cabina naranja, caja blanca, casa y palmeras. Segunda aparición con recorte cerrado sobre la cabina. |
| C | 1.08.14 AM (2).mp4 | Ayudante de gorra carga una caja. |
| D | 1.08.14 AM.mp4 | Interior del furgón. |
| E | 6.13.26 AM.mp4 | Usar solo la reacción final desde aproximadamente 00:13. Completar 4 s con pausa sobre la expresión final. Omitir el plano de dos cargadores para evitar confundir la recomendación de un ayudante. |

En `../grabacion/app_real/out/control/`, seguir c3-fotos → c3-seis-cajas → c3-respuesta-contenido → c3-inventario-aclarado → c3-cotizacion-final → c3-codigo-caso. Preparar para pegar «2 cajas de ropa, 2 de libros, 1 de utensilios de cocina y 1 de varios». Mostrar la referencia que devuelva la sesión. La captura c2-pide-otra-foto ofrece aclarar cajas. El caso previsto de dormitorio sí describe una foto borrosa, pero corresponde a otro inventario. Probar primero una foto oscura de la misma sala. Aplicar la variante del guion si no se reproduce. Nunca fabricar una alerta ni mezclar resultados de dormitorio y sala.

## Montaje y límites

1. Trabajar en una composición nueva de Remotion dentro de video_flow, con los recursos de producción en su propio directorio público. Usar 1920 × 1080, 30 fps, 2940 cuadros. Una Sequence por fila, inicio en segundos × 30 y duración por diferencia. Usar OffthreadVideo para clips, Audio para voz e Img para el cierre. Cortes directos, sin transiciones 3D.
2. Reservar los cuadros 660–2159 para la app. Centrar el celular vertical sobre fondo azul oscuro. Ampliar por cortes la tarjeta activa, sin estirar. Acortar esperas, mantener visibles los toques y dejar dos segundos para leer cada resultado. Rótulos blancos en el margen libre. Si falta tiempo, usar el PNG 05 con sonido ambiente.
3. Seguir [Plan de créditos](PLAN_CREDITOS.md) y [Checklist](CHECKLIST.md). Si una generación sigue pendiente al cerrar el montaje, usar su PNG nuevo con la voz en edición. Mantener siempre la placa final con los logos originales fuera de Flow.
4. Exportar MP4 H.264 con audio AAC. Comprobar que se entiende sin explicación previa, que se lee el rango con «Tarifas de ejemplo» y que el código aparece después de solicitar. Revisar que el plan se presente como objetivo de un viaje. Dejar la marca cuatro segundos. Confirmar duración inferior a 120 s.

**Prioridad de la rúbrica.** Proteger el recorrido hasta el código (30), las dos decisiones del agente (25), vehículo, ayuda y precio (20), el contraste entre cajas y el plan de carga (15), y la claridad de voz, rótulos y cierre (10).
