# Panel de Deska «Cotiza Carga» (versión mínima)

Hay un panel en `cotiza-carga/` con permiso `agent` y sdk 8. No usa internet: lleva dentro el catálogo de 66 objetos, los vehículos y las tarifas de ejemplo de `database/seeds/` de la rama `feature/frontend`. El archivo `datos.js` se generó a partir de esos datos.

## Acciones para el agente de Deska
| Acción | Tipo | Qué hace |
|---|---|---|
| `buscar_objeto` | lectura | Busca un mueble por nombre o sinónimo y devuelve sus medidas en cm y su peso en kg. |
| `cotizar` | lectura | Recibe la lista de objetos con sus cantidades y devuelve el volumen (con un 15 % de margen), el peso, el vehículo, los ayudantes y el rango de precio en US$. También lo muestra en el panel. |
| `guardar_cotizacion` | escritura | Guarda la cotización con un código `CC-AAAAMMDD-NNN` en `deska.storage`. |
| `ver_recorrido` | lectura | Muestra en el panel las 9 pantallas reales de la app desplegada (caso CASO-000007, IA real) y devuelve los pasos. |
| `listar_cotizaciones` | lectura | Devuelve las últimas 20 cotizaciones guardadas. |

La fórmula es la misma de referencia del backend (CT-005). Los objetos que no están en el catálogo no se suman y aparecen en `no_reconocidos`.

## Cómo cargarlo (Andy, unos 2 minutos)
1. En Deska, entra a **Marketplace → Tuyos → Mis paneles → Crear un panel → Cargar una carpeta**.
2. Elige la carpeta `docs/p4-producto-demo/panel_deska/cotiza-carga` (la que tiene `panel.json`).
3. Debe aparecer como **«Lista»**. Si Deska muestra problemas, copia el texto y pásamelo.
4. Para probarlo, ve a **Probar una acción** y elige `cotizar` con esta entrada: `{"objetos":[{"nombre":"sofá 3 plazas","cantidad":1},{"nombre":"cama 2 plazas","cantidad":1},{"nombre":"cajas medianas","cantidad":10}],"piso_sin_ascensor":true}`. El resultado esperado es **Camioneta de caja de 10 pies, 1 ayudante, 6.74 m³, 261 kg, US$ 90–110**.
5. Para probarlo con un agente, abre una tarea y pídele: «cotiza mi mudanza: 1 sofá, 1 cama de 2 plazas y 10 cajas medianas, y guárdala a nombre de Lucía».

## Publicarlo (opcional)
Para publicarlo hacen falta de 1 a 5 capturas en `screenshots/`. Luego se usa **Enviar…** en «Carpetas cargadas». Cada versión que usa `agent` pasa por revisión humana, así que es posible que no la aprueben antes del cierre.
