# Casos de prueba de Cotiza Carga (P4 · Producto y demo)

Responde a la **Solicitud a Producto y demo** del gestor del proyecto, puntos 04 y 05: tres casos de prueba con sus fotos y su inventario de referencia. Los catálogos (puntos 01 a 03) van en la rama `feature/p4-seeds` (`database/seeds/` + CSV en `docs/p4-producto-demo/datos_referencia/`).

## Qué hay aquí

| Archivo | Para qué sirve |
|---|---|
| `inventario_referencia.csv` | **Lo que de verdad hay en cada foto**: objeto, cantidad, medidas, peso y si el dato es **medido**, **estimado** o **simulado**. Se abre en Excel. |
| `escenarios.json` | Qué debe responder el agente en cada toma: calidad (`ok` / `repetir`), estado y la pregunta que hace. |
| `esperados/*.json` | La respuesta esperada del agente por toma, en el formato CT-002 (`ResultadoAnalisis`). **No se editan a mano:** salen de los dos archivos de arriba. |
| `fotos/<caso>/<grupo>/` | Fotos listas para el equipo: achicadas a 1600 px y **sin GPS ni metadatos**. |
| `fotos_originales/` | Donde tú dejas las fotos del celular. **No se sube a git** (las fotos originales traen la ubicación de tu casa). |
| `preparar_fotos.mjs` | Pasa las fotos de `fotos_originales/` a `fotos/` (achica, quita GPS y pone el nombre estándar). |
| `generar_esperados.mjs` | Revisa el CSV y regenera `esperados/`. Con `--check` solo revisa. |

## Los 3 casos

| Caso | Grupo y toma | Qué se fotografía | Qué debe hacer el agente |
|---|---|---|---|
| **1 · Foto clara** | `sala-01` · toma 1 | Sala con buena luz, de frente: sofá, mesa de centro, televisor y mueble de TV. | Lista los 4 objetos. `ok`, listo para confirmar. |
| | `sala-01` · toma 2 | **La misma sala desde otro ángulo** (de costado). | **No duplica nada**: siguen siendo 4 objetos. |
| | `cocina-01` · toma 1 | Cocina: refrigeradora, cocina de 4 hornillas, microondas y lavadora (si la tienes ahí). | Lista los electrodomésticos. |
| **2 · Foto mala + segunda foto** | `dormitorio-01` · toma 1 | **Mala a propósito:** luz apagada o contraluz de la ventana, un poco movida, y la puerta tapando la mitad del ropero. | `repetir`: dice **por qué** («la puerta tapa el ropero») y pide otra foto. |
| | `dormitorio-01` · toma 2 | Desde la entrada, luz encendida: se ve todo el ropero y la cómoda que antes no se veía. | Completa el inventario sin pedir una tercera foto. |
| **3 · Cajas cerradas** | `sala-cajas-01` · toma 1 | Sofá, mesa, televisor y **5 cajas medianas cerradas, sin escribir nada**. | `ok` (la foto está bien), pero **pregunta qué tienen las cajas**: no adivina. |
| | `sala-cajas-01` · toma 2 | Las mismas 5 cajas **abiertas o rotuladas con plumón**: 2 de ropa, 2 de libros, 1 de utensilios de cocina. | Consolida: **8 objetos, no 13** (es la misma prueba `sala_cajas_dos_tomas` que ya tiene P1). |

## Paso a paso para Andy (unas 2 horas)

**Antes de empezar:** cinta métrica, balanza de baño, 5 cajas medianas iguales (de un mercado o una tienda) con ropa, libros y utensilios, y el celular cargado.

1. **Ordena la escena** de cada caso como dice la tabla. Saca de cuadro caras, documentos, fotos familiares y el número de la casa.
2. **Toma las fotos en horizontal**, desde la puerta o una esquina, que se vea el piso alrededor de los muebles. Saca 2 o 3 por toma y luego eliges la mejor.
3. **Pasa las fotos a la PC** y ponlas en su carpeta. Ya están creadas:
   `fotos_originales/c1/sala-01/i1/`, `.../c1/sala-01/i2/`, `.../c1/cocina-01/i1/`, `.../c2/dormitorio-01/i1/` (la mala), `.../c2/dormitorio-01/i2/`, `.../c3/sala-cajas-01/i1/` (cajas cerradas) y `.../c3/sala-cajas-01/i2/` (cajas abiertas).
   Deja **solo la mejor** en cada carpeta, o varias si son del mismo momento y ángulo.
4. **Mide cada mueble** con la cinta: largo (el lado más largo), ancho (de adelante hacia atrás) y alto, en cm. **Pesa cada caja**: súbete a la balanza con la caja y réstale tu peso.
5. **Abre `inventario_referencia.csv` en Excel** y cambia los números por los tuyos. En cada dato que mediste, pon `medido` en `tipo_dato_medidas` o `tipo_dato_peso`. Si un objeto no lo tienes, borra su fila o cámbialo por el tuyo (usa un `catalogo_id` que exista en el catálogo de P2). Guarda como CSV.
6. **Corre los dos scripts** (o pídeselo a Claude):
   ```
   node preparar_fotos.mjs
   node generar_esperados.mjs
   ```
   El primero deja las fotos en `fotos/` sin GPS. El segundo revisa el CSV y te dice exactamente qué fila está mal, si alguna lo está.
7. **Avisa al equipo**: P1 usa las fotos para probar la visión. Su laboratorio las lee de `.local-ai/images/`: copia ahí la carpeta `fotos/`. Esa carpeta no se sube a git.

## Medido, estimado o simulado

- **medido**: lo mediste o pesaste tú con cinta o balanza. Es la referencia para validar la precisión.
- **estimado**: viene del catálogo o de una fuente pública; todavía no se midió. Así está todo hoy.
- **simulado**: dato inventado para una demo, sin respaldo. Evítalo en estos casos.
- **desconocido**: no se sabe (por ejemplo, el peso de una caja cerrada). En el JSON va como `null`, nunca `0`.

## Cómo se compara la respuesta del agente

- **Exactos:** `catalogo_id`, `cantidad`, `calidad`, `estado` y el tipo de acción.
- **Medidas:** dentro de ±15 % de la referencia (el agente devuelve las del catálogo).
- **Peso:** la referencia medida debe caer dentro del rango `[min, max]` del catálogo.
- **Nunca** se pide una tercera foto. Un peso desconocido es `null`.

## Por confirmar con P1

- El estado exacto de una foto mala en la toma 1. Aquí se usa `awaiting_information` con la acción `otra_fotografia`.
- Si el agente devuelve `categoria` con el nombre del catálogo de P2 (`recamara`) o con el nuestro (`dormitorio`). Por eso `categoria` no se compara.
