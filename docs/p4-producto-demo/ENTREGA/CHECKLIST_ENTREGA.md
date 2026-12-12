# Checklist de entrega — Cotiza Carga (Deskathon, cierre 1:00 p. m. hora de Perú, 12/12/2026)

Estado comprobado el 12/12/2026 ~10:45 (hora de Perú). ✅ verificado · ⚠️ atención · ⏳ pendiente de una persona · ❓ no pude verificarlo.

> ✅ **Actualización 12/12, 12:30 (hora de Perú):** el aviso 2.1 ya **no aplica**. La IA real quedó activada en la demo pública (`X-Simulado: false`, comprobado con una foto de sala). El flujo en el navegador se grabó completo con el caso `CASO-000007`, y el panel de Deska «Cotiza Carga» se probó con sus 5 acciones. La API respondió `{"status":"ok","db":"ok"}` a las 12:30.

## 1. Lo que ya está verificado

| Punto | Estado | Evidencia |
|---|---|---|
| Repo público | ✅ | `gh repo view`: `visibility: PUBLIC`, `isPrivate: false`, rama por defecto `develop` |
| Demo accesible sin login | ✅ | `https://cotiza-carga.onrender.com/` → HTTP 200; el navegador cargó la portada sin pedir sesión; cabecera «API conectada» |
| API viva | ✅ | `/health` → `{"status":"ok","db":"ok"}`; `/docs` → 200 |
| Flujo punta a punta por la API | ✅ | solicitud → foto (`/analizar`) → 2 preguntas (`/responder`) → `/confirmar` → `completed` con volumen 3.65 m³, camioneta, 2 ayudantes, **US$ 80–110**, `CASO-000002`, enlace de seguimiento y **PDF válido** (`%PDF-1.7`, 16.9 KB) |
| Flujo en el navegador | ⚠️ parcial | pasos 1 y 2 de la interfaz funcionan (POST /cotizaciones → 201, sin errores de consola). **No pude subir la foto desde el navegador**: el panel pidió permiso para ejecutar scripts y nadie respondió. Un miembro del equipo debe hacerlo (ver §5) |
| Panel con token (costos de IA) | ❓ | exige `X-Panel-Token` (sin token → 401). No tengo el token de producción; verificarlo a mano |
| Vista de celular | ❓ | el CSS tiene media queries (≤1120/860/700/560/370 px) y `<meta viewport>`, pero la emulación del panel de Deska no entregó un ancho real de 390 px. **No lo vi visualmente.** Probar en un celular real |

## 2. ⚠️ Lo que debe saber el equipo antes de enviar

1. **La demo pública corre el reconocimiento en SIMULACIÓN (`mock`).** Con 4 fotos distintas (sala, cocina, dormitorio, cajas) la API devolvió **el mismo inventario** (sofá, mesa de comedor, televisor, 5 cajas) y `"simulado": true`, `"proveedor": "mock"`. Es una decisión documentada (INT-004: «No habilites OpenRouter en el entorno público»), pero el video y la descripción **no pueden decir que la demo en vivo reconoce las fotos**. Consecuencias:
   - «Pide otra foto si sale mala» **no se puede mostrar en la demo pública** (el mock no mira la imagen).
   - Para el criterio «los agentes hacen el trabajo» la demo vale menos que un reconocimiento real.
   - **Decisión del equipo (antes de las 12:00):** (a) dejarlo en simulación y decirlo claro (ya está así en README y descripción), o (b) activar el modo real en Render solo durante la evaluación: variables `AI_PROVIDER=openrouter`, `AI_LAB_REAL_ENABLED=true` y `OPENROUTER_API_KEY` (clave **solo** en el panel de Render, con límite de crédito bajo en OpenRouter; el backend ya limita 6 fotos por cotización y 6 solicitudes/minuto). Si se activa, repetir la prueba de punta a punta y **actualizar README y descripción** (hoy dicen «simulación»).
2. **`.env` está versionado en `feature/frontend`** (commit «Env para pruebas»); `.gitignore` solo ignora `.env.*`, no `.env`. Contiene valores de prueba locales y un `PANEL_TOKEN`; **comprobé que ese token no abre el panel de producción (401)** y `OPENROUTER_API_KEY` está vacía, así que no hay clave de pago expuesta. Aun así, antes de fusionar a `develop`: `git rm --cached .env` y añadir `.env` a `.gitignore` (en un commit pequeño sobre `feature/frontend`). No reutilizar ese token en ningún despliegue.
3. **La rama por defecto `develop` está en el commit inicial** (`ba872ad`, README «estructura inicial»). Todo el producto vive solo en `feature/frontend` (116 commits por delante). Un jurado que abra el repo verá un proyecto vacío. Esto es lo más urgente de arreglar (ver §3).
4. **El README de `feature/frontend` está desactualizado** (dice que las rutas de IA no están registradas y que fotos→cálculo está pendiente) y Codex lo señaló como riesgo. Lo corrige el PR #12.
5. Textos viejos a alinear: `textos/descripcion_proyecto.md` dice «tres tamaños de camión» (el catálogo tiene **4**) y presenta como parte de la demo escenarios (foto mala, dormitorio) que la demo pública simulada no genera.
6. Placeholders de la portada: «San José, CR» / «Heredia, CR» (Costa Rica). Cosmético; cambiar a «Trujillo» si hay tiempo.

## 3. Qué rama/commit entregar (recomendación)

**Entregar el repositorio con la versión final en la rama por defecto.** Orden recomendado:

1. Fusionar **PR #12** (`docs/readme-estado` → `feature/frontend`, ya actualizado con demo, agente, real vs ilustrativo).
2. (Opcional, 2 min) commit pequeño en `feature/frontend`: sacar `.env` del control de versiones (§2.2).
3. Abrir y fusionar **`feature/frontend` → `develop`** (no existe ese PR; `develop` no tiene historial propio, la fusión es limpia: 0 commits propios, `feature/frontend` 116 por delante). Así el repo, al abrirlo, muestra el producto y el README nuevo.
4. En el portal, **indicar `develop` y el hash del commit final** (`git rev-parse --short develop`), no una rama móvil.
5. Alternativa si no quieren tocar `develop`: cambiar la rama por defecto del repo a `feature/frontend` (Settings → Branches) y entregar ese hash.
6. Revisar en Render si el despliegue sigue `feature/frontend` o `develop`: una fusión puede **disparar un redeploy** (la API tardará ~50 s en la primera visita). Hacer las fusiones **antes de las 12:00** y volver a probar la demo después.

## 4. Pull requests (solo recomendación; no fusioné nada)

| PR | Qué es | Recomendación |
|---|---|---|
| **#12** `docs/readme-estado` → `feature/frontend` | README con estado real, demo, agente, real vs ilustrativo | ✅ **Fusionar primero** |
| **`feature/frontend` → `develop`** (crear) | lleva el producto a la rama por defecto | ✅ **Crear y fusionar después de #12** |
| **#10** `feature/backend` → `develop` | backend de P2 (viejo) | ❌ **Cerrar sin fusionar.** `feature/backend` ya está contenida en `feature/frontend` (0 commits propios); fusionarlo antes duplicaría historia y puede crear conflictos |
| **#6** `feature/p4-seeds` → `feature/p2-catalogo` | seeds de P4 | ❌ **Cerrar sin fusionar.** Base `feature/p2-catalogo` ya cerrada y `feature/p4-seeds` ya está en `feature/frontend` |
| #11 | integración MVP | ya fusionado |

## 5. Lista para hacer antes de la 1:00 p. m. (en orden)

### Andy / el equipo
- [ ] **Decidir modo real vs simulación en la demo pública** (§2.1) y, si es real, configurar Render y repetir la prueba.
- [ ] Fusionar #12 → `feature/frontend`; sacar `.env` del repo; crear y fusionar `feature/frontend` → `develop`; cerrar #10 y #6.
- [ ] **Prueba de humo (3 min, en ventana privada y en un celular real):** abrir https://cotiza-carga.onrender.com/ → «Mudanza», origen/destino/distancia → «Comenzar» → subir una foto de `docs/p4-producto-demo/casos_demo/fotos/c1/sala-01/` → responder la pregunta de las cajas («3 con ropa y 2 con libros») → confirmar → ver precio → **abrir el PDF** → **ver estado del caso**. Si la mesa de comedor pide medidas, editarlas en la pantalla de confirmación (escribirlas como texto en la respuesta **no** las interpreta y la cotización pasa a revisión manual: es el comportamiento correcto, pero conviene saberlo).
- [ ] **Despertar los dos servicios de Render ~5 min antes** de cualquier revisión y justo antes de grabar/enviar (primera llamada ~50 s).
- [ ] Probar el **panel del negocio** con el token de producción: casos, revisión manual y costos de IA.
- [ ] **Video:** subir a Google Drive con acceso «Cualquier persona con el enlace», duración ≤ 2:00, ver el enlace en ventana privada, y pegar el enlace en `DESCRIPCION_PORTAL.md` (`[ENLACE DRIVE]`). Los primeros segundos deben mostrar el problema y el resultado, y el video no debe decir que la demo pública reconoce fotos reales si sigue en simulación. Incluir el crédito de la música (ya está en la descripción).
- [ ] Completar en `DESCRIPCION_PORTAL.md`: nombres y roles del equipo, `[CONFIRMAR]` de la prueba real con OpenRouter y de la rama/commit.
- [ ] Pegar la descripción en el portal y **enviar con margen** (cierre oficial: 12:00 m. hora de México = **1:00 p. m. Perú**; si el portal fija otra hora, manda el portal).
- [ ] Volver a abrir el repo **sin sesión de GitHub** (ventana privada) y comprobar que se ve el README nuevo y que no hay secretos.

### Cosas que NO hacer
- No poner `OPENROUTER_API_KEY` ni `PANEL_TOKEN` en ningún archivo del repo ni en el chat.
- No fusionar #10 ni #6.
- No editar `docs/p4-producto-demo/video_flow/` ni `grabacion/` mientras la otra tarea rehace el video.

## 6. Resumen de la prueba (para citar)

- Solicitud `COT-JKXBD5…` → inventario de 5 líneas (sofá, mesa, televisor, 3 cajas de ropa, 2 de libros) → `completed`.
- Resultado: volumen 3.65 m³ (4.20 con margen), peso 233 kg (máx. 313), **camioneta de caja 10 pies**, **2 ayudantes**, **US$ 80–110**, PDF, `CASO-000002`, seguimiento público funcionando.
- Medidas que el agente no sabe (mesa de comedor) → pregunta; si la respuesta no se entiende → `manual_review` con motivo «Faltan las medidas de: Mesa de comedor» (no inventa).
