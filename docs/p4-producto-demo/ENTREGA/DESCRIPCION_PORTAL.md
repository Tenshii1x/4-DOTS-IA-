# Descripción para el portal de la Deskathon — Cotiza Carga

> Texto listo para copiar. Todo lo marcado con `[…]` lo completa el equipo. Revisado contra la API en vivo el 12/12/2026.

## Nombre

**Cotiza Carga**

## Frase de una línea

Sube fotos de tu mudanza y un agente de IA te dice qué camión necesitas, cuántos ayudantes y cuánto puede costar, con PDF y código de seguimiento.

## El problema

Cotizar una mudanza hoy es lento y confuso: la persona no sabe cuántos metros cúbicos ni cuántos kilos tiene, la empresa pregunta lo mismo una y otra vez, y el precio final suele cambiar el día del traslado porque el camión era chico o faltaron ayudantes.

## La solución

Cotiza Carga convierte fotos de una mudanza en una cotización revisable. La persona no necesita saber volumen, peso ni tamaño de camión: sube fotos de sus espacios, el agente reconoce los objetos, pregunta lo que no puede saber y entrega una recomendación de vehículo, ayudantes y rango de precio.

## Qué hace el agente (paso a paso)

1. **Reconoce** los objetos y sus cantidades en cada foto y los cruza con un catálogo de 66 artículos de mudanza para obtener medidas y un rango de peso.
2. **Detecta la incertidumbre y no inventa:** lo que no sabe queda como «desconocido». Si una foto no sirve, explica por qué y pide otra (máximo 2 por área).
3. **Pregunta por las cajas cerradas:** la persona responde con texto («3 con ropa y 2 con libros»), con un peso o con «no sé». Las cajas se separan por contenido.
4. **La persona confirma** el inventario (puede corregir, agregar o quitar).
5. **Calcula** volumen (con margen), peso, vehículo (4 opciones), número de ayudantes y un rango de precio. Si faltan datos críticos, **no da precio** y pasa a revisión manual con el motivo.
6. **Entrega** un PDF, un código de caso (`CASO-000002`) y un enlace público de seguimiento.
7. **Panel del negocio:** casos, revisiones manuales y **consumo y costo de las llamadas de IA**.

## Para quién

- Familias que se mudan y quieren un precio claro antes de contratar.
- Empresas de mudanzas y fletes que quieren recibir solicitudes ya ordenadas (inventario, volumen, peso, acceso) en lugar de preguntas repetidas.

## Qué es real y qué es ilustrativo

**Real y comprobado de punta a punta en la demo en vivo (12/12/2026):** crear la solicitud, subir foto, responder las preguntas del agente, confirmar el inventario, cálculo de volumen/peso/vehículo/ayudantes/precio, PDF, código de caso, enlace de seguimiento y panel del negocio.

**Importante, dicho con transparencia:**

- **La demo pública usa el reconocimiento de fotos en modo simulación:** devuelve siempre el mismo inventario de ejemplo (sofá, mesa, televisor y 5 cajas cerradas), sin mirar la foto. La pantalla lo avisa («Modo demostración — Datos simulados»). Lo dejamos así a propósito para no exponer una clave de pago en un sitio público.
- **El reconocimiento real** usa OpenRouter con el modelo `google/gemini-3.5-flash-lite` y se activa con variables de entorno (`AI_PROVIDER=openrouter`, clave propia). El equipo lo probó localmente desde escritorio con una cotización completa [CONFIRMAR: el equipo debe verificar este dato antes de enviar]. `qwen/qwen3.8-flash` está configurado como modelo de revisión, pero la cascada automática no está activa.
- **No publicamos métricas de precisión** del reconocimiento: no las hemos medido con fotos reales.
- **Las tarifas son de ejemplo, en dólares (US$)** y no son precios comerciales ni de Perú; cada empresa debe cargar las suyas. Pesos y medidas del catálogo son referencias, no mediciones.
- **Primera carga lenta:** la demo está en un plan gratuito que se duerme; la primera visita puede tardar ~50 segundos.

## Stack

React + Vite + TypeScript · FastAPI + SQLAlchemy + Alembic · PostgreSQL · OpenRouter (modelos de visión) · Docker Compose · Render. Construido con la ayuda de agentes de IA de programación.

## Enlaces

- **Repositorio (público):** https://github.com/Tenshii1x/4-DOTS-IA-  — rama de la versión final: `feature/frontend` [CONFIRMAR rama/commit definitivo según CHECKLIST_ENTREGA.md]
- **Demo en vivo (sin iniciar sesión):** https://cotiza-carga.onrender.com/
- **API y documentación:** https://cotiza-carga-api.onrender.com/docs
- **Video (máx. 2 min, acceso sin cuenta):** [ENLACE DRIVE]

## Equipo

**4dotsIA** — [NOMBRES Y ROLES DE LAS 4 PERSONAS].

## Créditos

Música: «Carefree» de Kevin MacLeod ([incompetech.com](https://incompetech.com)), bajo licencia [Creative Commons Atribución 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). Fragmento editado con fundidos y ajuste de volumen.
Fotos de demostración: Pexels (licencia libre; fuentes en `docs/p4-producto-demo/casos_demo/FUENTES_FOTOS.md`).
