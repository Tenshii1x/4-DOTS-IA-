# Respuestas de P4 (Producto y demo) · 11/12

## 1. Para gerencia (copiar y pegar)

Hola. Gracias por la revisión. Esto es lo que ya quedó:

- **Cajas:** la cantidad correcta es **6**. Corregí el LEEME de los casos; el CSV, `escenarios.json` y los esperados ya decían 6.
- **Categoría:** pasé `dormitorio` a **`recamara`** en las semillas y en los casos, igual que P2.
- **`caja-mediana-varios`:** está en mi PR #6 y entra a las semillas de P2 cuando se fusione.
- **Fotos de mala calidad:** de acuerdo. El caso 2 ya usa `calidad="repetir"`, `awaiting_information` y la acción `otra_fotografia`. Si después de la segunda toma no alcanza, pasa a `manual_review` (lo dejé escrito en el LEEME).
- **Variantes nuevas:** estoy agregando sofá seccional en L y en U, lámpara de mesa, credenza, cesta de almacenamiento, torre de computadora independiente, monitor y plantas pequeña y mediana, con medidas, rangos de peso, sinónimos y fuentes. Van en el PR #6. [hora en que queda]
- Las fotos y los resultados esperados están en `docs/p4-producto-demo/casos_demo/`, en la rama **`feature/productodemo`** (le cambié el nombre).

## 2. Para P2 (copiar y pegar)

Hola. Sobre el PR #6:

- Cuando tu cadena entre a `develop`, hago el rebase del PR #6 sobre `develop`.
- Entendido: quitar algo del JSON lo desactiva (`activo=false`).
- Agregué al validador los mismos rangos del contrato: medidas de 0.1 a 2000 cm y peso de 0.01 a 5000 kg. Todo pasa.
- **Varillas de 12 m:** no cabían en ningún vehículo. Agregué un 4.º vehículo, un **camión plataforma de 40 pies** (unos 12.2 m de largo), y el validador ahora revisa que cada objeto del catálogo quepa en al menos un vehículo.

**Lo que decide el equipo (propuesta):**

1. **Moneda:** **USD**, con tarifas genéricas de ejemplo. Así lo decidimos para la demo.
2. **Acceso:** propongo tres valores con su recargo sobre el precio:
   - `normal` = 1.0, sin recargo;
   - `restringido` = 1.1, +10 % (calle angosta, estacionar a más de 30 m, horario limitado);
   - `dificil` = 1.25, +25 % (escaleras angostas, sin ascensor desde el piso 4, cargar a pulso por pasillos).
   Los nombres son los que ya tiene `tarifas.json`; solo falta escribir qué significa cada uno.
3. **Objetos que «requieren revisión»** (por ejemplo, una caja de contenido desconocido):
   - El agente **pregunta primero** con `confirmar_contenido` (descripción, foto o peso).
   - Si el usuario responde «no sé», se cotiza con la ficha **`caja-mediana-varios`** usando su peso **máximo** (no el estimado), con `requiere_revision=true`, y el PDF lo dice: «X objetos con contenido por confirmar».
   - Si más de 3 objetos quedan así, o alguno no cabe en ningún vehículo, la cotización pasa a `manual_review` para que el negocio ponga el precio a mano.

¿Les parece bien?
