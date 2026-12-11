# Datos semilla (seeds)

El backend carga estos archivos en la base de datos **cada vez que arranca**. Para cambiar medidas, pesos o precios no hace falta tocar código.

| Archivo | Qué contiene |
|---|---|
| `tipos_servicio.json` | Servicios disponibles y si se cobran por `volumen` o por `peso` |
| `vehiculos.json` | Los 3 vehículos: `dimensiones_interiores_cm`, `capacidad_m3`, `carga_util_kg` (no el peso bruto), tarifa base, tarifa por km, ayudantes base y `orden` de tamaño |
| `tarifas.json` | Por tipo de servicio: costo por ayudante, por piso sin elevador, por kg, margen de volumen, rango de precio y `factores_acceso` |
| `catalogo_<servicio>.json` | Objetos con `medidas_cm` = `[largo, ancho, alto]`, `peso_unitario_kg` = `{min, estimado, max}` por pieza, `contenido` (cajas) y `sinonimos` |

Cada archivo de catálogo trae `fuente` ("dato de ejemplo", "medición P4"…), y un objeto la puede cambiar con su propio `fuente`.
Las cajas se distinguen por `contenido`: `caja-mediana` (contenido desconocido, rango de peso amplio) y `caja-mediana-libros`, `-ropa`, etc.

## Cómo editar (P4)

1. Cambia el JSON: por ejemplo, las medidas reales de un objeto.
2. Reinicia el backend: `docker compose restart backend`.
3. Revisa el resultado en http://localhost:8000/docs → `GET /api/catalogo`.

Reglas:
- `codigo` identifica al objeto: minúsculas, números y guiones (`sofa-3-plazas`). Si cambias el código se crea un objeto nuevo.
- `sinonimos`: cómo puede llamarlo la visión o la persona ("refri", "nevera"). Ayudan a que el match encuentre el objeto. No hace falta poner acentos.
- Quitar un objeto, vehículo o tipo de servicio del JSON **no** lo borra de la BD (para no romper casos ya registrados): al reiniciar queda inactivo y deja de usarse. Si lo vuelves a poner, se reactiva.
- Medidas entre 0.1 y 2000 cm y pesos entre 0.01 y 5000 kg (los mismos límites del contrato).
- Si un archivo tiene un error, el backend no arranca y el log dice qué campo falla: `docker compose logs backend`.

Moneda del proyecto: **USD**. Tarifas y vehículos son los de P4 (camiones de caja de 10, 15 y 26 pies, con su `fuente`); los precios siguen siendo de ejemplo. El resto del catálogo sigue con datos de muestra hasta que entre el feature de P4.
