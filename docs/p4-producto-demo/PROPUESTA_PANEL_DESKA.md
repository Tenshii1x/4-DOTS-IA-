# Propuesta · Cotiza Carga como panel de Deska

**De:** P4 (Producto y demo) · **Para:** P1, P2, P3 y gerencia · **Fecha:** 12/12/2026
**Decisión que pedimos:** ¿hacemos una versión mínima del panel antes de la entrega de hoy a mediodía? (Sí / Después de entregar / No)

---

## 1. En una frase

Un panel de Deska llamado **«Cotiza Carga»** donde **el propio agente de Deska hace la cotización**: mira las fotos de la mudanza, usa las acciones del panel para buscar cada objeto en nuestro catálogo, pregunta lo que falta y obtiene el volumen, el camión, los ayudantes y el precio. El panel muestra el resultado y lo guarda.

## 2. Por qué vale la pena

- **Bono de la rúbrica:** hasta **+10 puntos** por integración con Deska.
- **Refuerza «agentes que hacen el trabajo» (25 pts):** en el panel el agente no solo responde, **opera nuestra herramienta** (busca, pregunta, calcula y guarda).
- **Encaja con el tema «Agentes para todos»:** cualquier usuario de Deska podría cotizar su mudanza sin instalar nada.
- **Reutiliza lo que ya tenemos:** el catálogo y los vehículos de `database/seeds/`, las tarifas de ejemplo y la fórmula de cálculo (CT-005).

## 3. Qué permite Deska (y qué no)

Leído en la documentación oficial: [tutorial](https://deska.dev/es/docs/tutorial-first-panel), [manifiesto](https://deska.dev/es/docs/panel-manifest), [SDK](https://deska.dev/es/docs/panel-sdk), [sandbox](https://deska.dev/es/docs/panel-sandbox) y [publicación](https://deska.dev/es/docs/panel-publishing).

| Se puede | No se puede |
|---|---|
| Un panel es una carpeta con `panel.json` + HTML/CSS/JS, **sin compilar ni servidor** | Llamar a `localhost` ni a una IP. Solo `https` a dominios declarados, y hoy **no tenemos backend público** |
| Declarar **acciones** (1 a 16) que el agente de Deska invoca (permiso `agent`, `sdk: 4`) | Combinar `agent` con `network`: **un panel con acciones de agente no puede llamar a internet** |
| Guardar datos (`deska.storage`, 50 MB) y archivos (`deska.files`) | Guardar claves de API ni traer su propia IA |
| Subir fotos con `<input type="file">` y descargar con `deska.files.save` | Usar cámara, `iframe`, scripts de CDN ni `localStorage` |
| Probarlo **cargando la carpeta** en Deska (Marketplace → Tuyos → Crear un panel) | Publicarlo en la comunidad al instante: **Deska revisa cada versión** antes de publicarla |

**Conclusión:** la app actual (frontend + backend + IA propia) **no se puede meter tal cual**. Lo que sí encaja es un panel **autónomo**: el catálogo y la fórmula van dentro del panel, y la «vista» de las fotos la pone el agente de Deska.

## 4. Cómo funcionaría (flujo)

1. El usuario abre el panel «Cotiza Carga» y le dice al agente de Deska: *«Cotiza mi mudanza»*, adjuntando las fotos.
2. El agente reconoce los objetos y llama a **`buscar_objeto`** por cada uno → el panel devuelve las medidas y el peso de nuestro catálogo (o «no encontrado»).
3. Si hay cajas cerradas o una foto mala, el agente **pregunta al usuario** (las mismas reglas del contrato: no adivina, máximo 2 tomas).
4. El agente llama a **`registrar_inventario`** → el panel muestra la lista en pantalla.
5. El agente llama a **`cotizar`** (con origen, destino, km y piso) → el panel calcula volumen, peso, vehículo, ayudantes y rango de precio con nuestras tarifas de ejemplo, y lo muestra.
6. El agente llama a **`guardar_cotizacion`** → queda guardada con un código (ej. `COT-2026-0001`) y se puede descargar como resumen.

### Acciones propuestas

| Acción | Tipo | Entrada | Salida |
|---|---|---|---|
| `buscar_objeto` | read | `nombre`, `categoria?` | `catalogo_id`, `medidas_cm`, `peso_kg`, `requiere_2_personas` o `no_encontrado` |
| `registrar_inventario` | write | lista de objetos (contrato CT-002: `nombre`, `cantidad`, `medidas_cm`, `peso_kg`, `estimado`) | inventario mostrado en el panel |
| `cotizar` | read | `km`, `piso_sin_elevador`, `acceso` (normal / restringido / difícil) | `volumen_m3`, `peso_kg`, `vehiculo`, `ayudantes`, `precio {min, max, moneda}` |
| `guardar_cotizacion` | write | — | `codigo`, fecha |

### Borrador de `panel.json`

Hay que confirmarlo con la referencia al construirlo, porque el detalle de las acciones no se pudo leer completo.

```json
{
  "schema": 1,
  "id": "cotiza-carga",
  "name": "Cotiza Carga",
  "version": "0.1.0",
  "description": "Cotiza tu mudanza con el agente: inventario, camión, ayudantes y precio.",
  "author": "4dotsIA",
  "sdk": 4,
  "permissions": ["agent"],
  "contributes": { "panel": { "entry": "index.html", "scope": "workspace", "size": { "width": 420, "height": 640 } } },
  "agent": {
    "summary": "Cotizador de mudanzas: busca objetos en el catálogo, arma el inventario y calcula camión y precio.",
    "actions": [
      { "name": "buscar_objeto", "kind": "read", "description": "..." },
      { "name": "registrar_inventario", "kind": "write", "description": "..." },
      { "name": "cotizar", "kind": "read", "description": "..." },
      { "name": "guardar_cotizacion", "kind": "write", "description": "..." }
    ]
  }
}
```

Carpeta: `integrations/deska-panel/` con `panel.json`, `index.html`, `app.css`, `app.js`, `datos/catalogo.json`, `datos/vehiculos.json`, `datos/tarifas.json`, `icon.svg` y `screenshots/`.

## 5. Reparto propuesto (versión mínima, unas 4 a 6 horas en total)

| Quién | Qué | Horas |
|---|---|---|
| **P2 · Backend** | Exportar el catálogo, los vehículos y las tarifas a JSON para el panel y pasar la fórmula de `calcular_cotizacion` (CT-005) a una función JS, con el mismo resultado que el backend en los 3 casos | 1–1.5 |
| **P1 · Agente** | Escribir las descripciones de las 4 acciones y del `summary`, que son las «instrucciones» del agente de Deska (no adivinar cajas, pedir otra foto, máximo 2 tomas) | 0.5–1 |
| **P3 · Frontend** | Pantalla del panel con el mismo estilo de la app (inventario, cotización y botón de descarga), usando las variables de tema de Deska | 1.5–2 |
| **P4 · Producto y demo** | `panel.json`, armar la carpeta, probar los 3 casos dentro de Deska, capturas y mencionarlo en el video y en la descripción | 1–1.5 |

P4 puede armar un primer esqueleto con datos de muestra para que cada uno complete su parte.

## 6. Riesgos y cómo los cubrimos

- **Tiempo (entrega hoy a mediodía):** si a las 10 a. m. no funciona, **no se entrega** y nos quedamos con lo actual. El video no depende del panel.
- **No pasa la revisión de Deska a tiempo:** se presenta cargado desde la carpeta, que funciona con las mismas reglas. Hay que confirmar con la organización si eso cuenta para el bono.
- **Detalle de las acciones del agente:** la documentación de esa parte no se pudo leer entera. El primer paso es una prueba de 30 minutos con una sola acción (`cotizar`). Si falla, se cancela.
- **Precios:** son tarifas **de ejemplo** en USD y el panel lo dice en pantalla.

## 7. Lo que necesitamos de cada uno

1. **Gerencia:** sí o no, y preguntar a la organización si un panel **cargado localmente** (sin publicar) cuenta para el bono de Deska.
2. **P1, P2 y P3:** confirmar si tienen esas horas sin frenar lo que les falta del MVP. **El MVP va primero.**
