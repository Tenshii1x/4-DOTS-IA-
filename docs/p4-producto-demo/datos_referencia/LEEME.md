# Datos de referencia de Cotiza Carga (P4)

## Para todos (no hace falta programar)

- Los datos **de verdad** viven en `database/seeds/*.json`. Los CSV de esta carpeta son una **copia para leer en Excel**.
  Si editas un CSV, el sistema no se entera: hay que cambiar el JSON.
- Abre los CSV con doble clic (salen con tildes). Cada fila dice de dónde salió el dato:
  - `origen_dato` = **medido** (ficha del fabricante o de la tienda), **estimado** (cálculo o guía) o **simulado** (de ejemplo).
  - `fuente` = un código que se busca en `FUENTES.md`, donde está el enlace.
- **Las tarifas son de EJEMPLO y en dólares (USD).** Sirven para la demo, no para cobrar.

| Archivo | Qué tiene |
|---|---|
| `catalogo_objetos.csv` | Cada objeto: medidas (cm), volumen (m³), peso mínimo / estimado / máximo (kg) |
| `pesos_cajas.csv` | Cajas chica, mediana y grande con ropa, libros, cocina, herramientas o varios |
| `vehiculos.csv` | Los 4 vehículos: medidas interiores, m³, carga útil y tarifa de ejemplo |
| `condiciones_precio.csv` | Lo que sube o baja el precio: ayudantes, pisos sin elevador, acceso, redondeo, rango |
| `FUENTES.md` | De dónde sale cada dato y cómo se calcularon los pesos de las cajas |

## Para P2 (y quien edite los JSON)

```bash
node docs/p4-producto-demo/datos_referencia/validar_seeds.mjs   # debe decir OK
node docs/p4-producto-demo/datos_referencia/exportar_csv.mjs    # vuelve a generar los 4 CSV
```

- Node puro, sin dependencias. `comun.mjs` tiene las rutas y lee la tabla de `FUENTES.md`.
- El validador copia las reglas de `backend/app/seed.py` (campos permitidos, `min ≤ estimado ≤ max`, `normal` en
  `factores_acceso`) y suma las de P4: códigos kebab-case únicos, medidas > 0, `capacidad_m3` a ±15 % de
  largo × ancho × alto, vehículos crecientes según `orden` y que cada `fuente` exista en `FUENTES.md`.
- La plataforma abierta se valida por longitud de cubierta; su `capacidad_m3` es una estimación de carga abierta, no volumen geométrico cerrado. Un objeto sin `fuente` propia hereda la del archivo (`dato de ejemplo`): todavía no lo verificó P4.
- Para agregar una fuente nueva: añade una fila a la tabla de `FUENTES.md` (`| \`id\` | medido/estimado/simulado | descripción | URL |`).
