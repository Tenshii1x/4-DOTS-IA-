# Datos semilla (seeds)

El backend carga estos archivos en la base de datos **cada vez que arranca**. Para cambiar medidas, pesos o precios no hace falta tocar código.

| Archivo | Qué contiene |
|---|---|
| `tipos_servicio.json` | Servicios disponibles y si se cobran por `volumen` o por `peso` |
| `vehiculos.json` | Los vehículos activos: `dimensiones_interiores_cm`, `capacidad_m3`, `carga_util_kg` (no el peso bruto), tarifa base, tarifa por km, ayudantes base y `orden` de tamaño |
| `tarifas.json` | Por tipo de servicio: costo por ayudante, por piso sin elevador, por kg, margen de volumen, rango de precio y `factores_acceso` |
| `catalogo_<servicio>.json` | Objetos con `medidas_cm` = `[largo, ancho, alto]`, `peso_unitario_kg` = `{min, estimado, max}` por pieza, `contenido` (cajas) y `sinonimos` |

Cada archivo de catálogo trae `fuente` ("dato de ejemplo", "medición P4"…), y un objeto la puede cambiar con su propio `fuente`.
Las cajas se distinguen por `contenido`: `caja-mediana` (contenido desconocido, rango de peso amplio) y `caja-mediana-libros`, `-ropa`, etc.

## Cómo editar (P4)

1. Cambia el JSON: por ejemplo, las medidas reales de un objeto.
2. Reinicia el backend: `docker compose restart backend`.
3. Revisa el resultado en http://localhost:8000/docs → `GET /api/v1/catalogo`.

Reglas:
- `codigo` identifica al objeto: minúsculas, números y guiones (`sofa-3-plazas`). Si cambias el código se crea un objeto nuevo.
- `sinonimos`: cómo puede llamarlo la visión o la persona ("refri", "nevera"). Ayudan a que el match encuentre el objeto. No hace falta poner acentos.
- Quitar un objeto, vehículo o tipo de servicio del JSON no lo borra de la BD: al reiniciar queda inactivo; si vuelve a incluirse, se reactiva.
- Medidas entre 0.1 y 2000 cm y pesos entre 0.01 y 5000 kg (límites del contrato).
- Si un archivo tiene un error, el backend no arranca y el log dice qué campo falla: `docker compose logs backend`.

Mudanza: medidas y pesos reales en los objetos con `fuente` propia; los demás siguen como dato de ejemplo. Tarifas en **USD y EXPERIMENTALES** (AI-010.B, viaje privado: base de la camioneta USD 60 con 15 km incluidos y el ayudante base; no son precios comerciales definitivos). Detalle y fuentes: `docs/p4-producto-demo/datos_referencia/FUENTES.md`.
