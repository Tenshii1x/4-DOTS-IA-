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

## Los 3 casos (fotos de Pexels, licencia libre; fuentes en `FUENTES_FOTOS.md`)

| Caso | Grupo y toma | Qué se ve en la foto | Qué debe hacer el agente |
|---|---|---|---|
| **1 · Foto clara** | `sala-01` · toma 1 | Sala: sofá, televisor, mueble de TV, escritorio y silla. | Lista los **5 objetos**. `ok`, listo para confirmar. |
| | `sala-01` · toma 2 | **La misma sala desde otro ángulo** (recorte simulado de la toma 1). | **No duplica nada**: siguen siendo 5 objetos. |
| | `cocina-01` · toma 1 | Cocina: 2 refrigeradoras y una cocina. | Lista los **3 electrodomésticos**. |
| **2 · Foto mala + segunda foto** | `dormitorio-01` · toma 1 | **Mala a propósito** (simulada con ffmpeg: oscura, borrosa, con ruido y recortada): se ve la cama, la mesa lateral queda fuera. | `calidad="repetir"`, `awaiting_information`, acción `otra_fotografia`: dice **por qué** («no distingo la mesa lateral») y pide otra foto. |
| | `dormitorio-01` · toma 2 | La foto buena: cama y mesa lateral. | Completa el inventario (2 objetos). Si aún faltara información, pasa a `manual_review`; **nunca** pide una tercera foto. |
| **3 · Cajas cerradas** | `sala-cajas-01` · toma 1 | Sofá, lámpara de pie y **6 cajas medianas cerradas**. | `ok` (la foto está bien), `awaiting_information` y acción `confirmar_contenido`: **pregunta qué tienen las cajas**; no adivina. Peso de las cajas = `null`. |
| | `sala-cajas-01` · toma 2 | Las mismas **6 cajas** con su contenido declarado: 2 de ropa, 2 de libros, 1 de utensilios y 1 de varios. | Consolida sin sumar tomas: sofá 1, lámpara 1 y las 6 cajas agrupadas por contenido (**8 unidades en 6 filas**). |

> La cantidad correcta de cajas es **6** (así está en el CSV, en `escenarios.json` y en `esperados/`).

## Cómo se actualizan

1. Las fotos originales van en `fotos_originales/<caso>/<grupo>/i1|i2/` (no se suben a git).
2. Si cambias algo, edita `inventario_referencia.csv` o `escenarios.json` y corre:
   ```
   node preparar_fotos.mjs
   node generar_esperados.mjs
   ```
3. P1 usa las fotos para probar la visión: su laboratorio las lee de `.local-ai/images/` (copia ahí la carpeta `fotos/`; esa carpeta no se sube a git).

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

## Acordado con el equipo

- Foto mala en la toma 1: `calidad="repetir"`, estado `awaiting_information` y acción `otra_fotografia`. Si después de la segunda toma sigue sin información suficiente, pasa a `manual_review`.
- Categorías con los nombres del catálogo de P2 (`recamara`, no `dormitorio`).
