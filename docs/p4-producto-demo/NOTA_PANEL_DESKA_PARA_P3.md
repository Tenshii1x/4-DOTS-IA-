# Nota para P3 · Formato del panel de Deska (vale +10)

> De P4 (Producto y demo), 10/12. Sale de la lista «Por confirmar» del plan.

## De dónde sale
Deska trae instalado un panel comunitario hecho por **Pasho**, el organizador: **«Pizarra»** v1.2.0. Es el molde oficial más cercano que tenemos.
En una PC con Deska está en:
`%APPDATA%\Deska\panels\packages\pizarra\1.2.0\`
(Úsenlo como **referencia**. No copien su código tal cual, porque no sabemos su licencia.)

## Lo mínimo que lleva un panel
```
cotiza-carga-panel/
├── panel.json      ← manifiesto
├── index.html      ← entrada
├── app.js          ← lógica (módulo ES)
├── app.css
└── icon.svg
```

### `panel.json` (mismo esquema que Pizarra)
```json
{
  "schema": 1,
  "id": "cotiza-carga",
  "name": "Cotiza Carga",
  "version": "0.1.0",
  "description": "Sube fotos de lo que quieres mover y recibe camión, ayudantes y rango de precio.",
  "author": "4 DOTS IA",
  "icon": "icon.svg",
  "color": "#F2894B",
  "category": "productivity",
  "permissions": [],
  "network": ["<dominio-de-nuestra-api>"],
  "sdk": 1,
  "contributes": {
    "panel": { "entry": "index.html", "scope": "workspace", "size": { "width": 560, "height": 560 } }
  }
}
```
- **`network`**: Pizarra lo deja vacío (`[]`). Si el panel llama a nuestra API, **hay que declarar el dominio aquí**, o Deska lo bloquea.
- **`permissions`**: Pizarra solo pide `clipboard-write`.

### `index.html`: cómo se carga la librería de Deska
```html
<script src="/__deska/sdk.js"></script>
<script type="module" src="app.js"></script>
```

### Funciones de Deska que usa Pizarra (`app.js`)
| Función | Para qué |
|---|---|
| `const init = await deska.ready()` | Esperar a Deska. Trae `init.theme.mode` (claro u oscuro). |
| `await deska.storage.get(clave)` / `deska.storage.set(clave, valor)` | Guardar datos del panel (por ejemplo el último caso cotizado). Pizarra solo muestra «Guardado» cuando `set` termina. |
| `deska.on('theme', fn)` | Seguir el modo claro u oscuro de Deska. |
| `deska.on('visibility', ({visible}) => …)` | Saber si el panel se ocultó. |
| `deska.setTitle(texto)` | Cambiar el título del panel (por ejemplo «Caso #CC-0012»). |
| `deska.clipboard.write(...)` | Copiar al portapapeles (requiere el permiso `clipboard-write`). |

## Idea para sumar en «los agentes hacen el trabajo» (25 pts)
Desde Deska, los agentes pueden ver los paneles conectados a una tarea y llamar sus **acciones** (cada una de lectura o escritura y con su esquema de entrada). Si nuestro panel expone, por ejemplo, la acción **`cotizar`** (entrada: fotos o lista de objetos y ruta; salida: camión, rango y número de caso), un agente de Deska podría cotizar por la persona.
**Por confirmar con la organización:** cómo se declaran esas acciones en `panel.json` (Pizarra no tiene ninguna) y cómo se carga un panel en modo desarrollo (en `panels/index.json` hay una lista `"dev": []`).

## Preguntas para la organización (antes de la hora 4)
1. ¿Cómo se instala un panel nuestro en modo desarrollo?
2. ¿Cómo se declaran las acciones que un agente puede llamar?
3. ¿El jurado lo prueba instalado en Deska, o basta mostrarlo en el video?
