# Descripción para el portal de la Deskathon — Cotiza Carga

> Texto listo para copiar. Revisado contra la API en vivo el 12/12/2026.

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

**Real y comprobado de punta a punta en la demo en vivo (12/12/2026), incluido el reconocimiento con IA:** crear la solicitud, subir foto, responder las preguntas del agente, confirmar el inventario, cálculo de volumen/peso/vehículo/ayudantes/precio, PDF, código de caso, enlace de seguimiento y panel del negocio.

**Importante, dicho con transparencia:**

- **La demo pública usa IA real:** el reconocimiento de fotos lo hace un modelo de visión vía OpenRouter (`google/gemini-3.5-flash-lite`) y responde a lo que hay en cada foto (comprobado el 12/12/2026). `qwen/qwen3.8-flash` está configurado como modelo de revisión, pero la cascada automática no está activa. Para cuidar el gasto hay límites: 6 fotos por cotización y 6 solicitudes por minuto.
- **No publicamos métricas de precisión** del reconocimiento: no las hemos medido con fotos reales.
- **Las tarifas son de ejemplo, en dólares (US$)** y no son precios comerciales ni de Perú; cada empresa debe cargar las suyas. Pesos y medidas del catálogo son referencias, no mediciones.
- **Primera carga lenta:** la demo está en un plan gratuito que se duerme; la primera visita puede tardar ~50 segundos.

## Integración con Deska

**Panel de Deska «Cotiza Carga», instalado y probado en Deska el 12/12/2026** (`docs/p4-producto-demo/panel_deska/cotiza-carga/`, permiso `agent`, sdk 8). El agente de Deska puede usar 5 acciones:

- `buscar_objeto`: busca un mueble en el catálogo (medidas y peso).
- `cotizar`: calcula volumen, peso, vehículo, ayudantes y rango de precio, y lo muestra en el panel.
- `guardar_cotizacion`: guarda la cotización con un código `CC-AAAAMMDD-NNN` (probado: respondió `ok`).
- `ver_recorrido`: muestra en el panel el **recorrido funcional de la app real** (9 pantallas del caso CASO-000007 con IA real: foto → reconoce → pregunta → confirma → cotiza → PDF y código).
- `listar_cotizaciones`: lista las cotizaciones guardadas.

Usa el mismo catálogo, los mismos vehículos y las mismas tarifas de ejemplo que la app, y funciona sin internet. Además, todo el proyecto se construyó orquestando agentes (Claude Code y Codex) desde Deska.

## Stack

React + Vite + TypeScript · FastAPI + SQLAlchemy + Alembic · PostgreSQL · OpenRouter (modelos de visión) · Docker Compose · Render. Construido con la ayuda de agentes de IA de programación.

## Enlaces

- **Repositorio (público):** https://github.com/Tenshii1x/4-DOTS-IA-  — rama principal `develop` (versión final integrada)
- **Demo en vivo (sin iniciar sesión):** https://cotiza-carga.onrender.com/
- **API y documentación:** https://cotiza-carga-api.onrender.com/docs
- **Video (máx. 2 min, acceso sin cuenta):** https://drive.google.com/file/d/1azRCzeOfGjtvObLNOt5mbtqbNTwhU6Em/view (carpeta: https://drive.google.com/drive/folders/1G0WRefaqxzfd5-0nv3KT3Roh17IpGN7z?usp=drive_link)

## Equipo

**4dotsIA** — Andy Hernández (P4 · Producto, demo y despliegue), Hersal Alfaro, Jose Sandino y Tenshii1x (IA, backend y frontend).

## Créditos

Video: personaje y escenas generados con Google Flow (Veo) y Nano Banana; voz con ElevenLabs. Panel de Deska incluido en `docs/p4-producto-demo/panel_deska/`.
Fotos de demostración: Pexels (licencia libre; fuentes en `docs/p4-producto-demo/casos_demo/FUENTES_FOTOS.md`).
