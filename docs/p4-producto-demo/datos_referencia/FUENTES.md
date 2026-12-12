# Fuentes de los datos semilla (P4)

> **Aviso:** las **tarifas están en USD y son montos de EJEMPLO** (decisión del equipo de producto para la demo).
> Se calibraron con precios públicos de alquiler de camiones y de mudanceros, pero **no son una cotización real**
> de ninguna empresa. Las medidas y pesos de objetos y vehículos sí salen de fichas de fabricantes y tiendas.
> Consultado el 10/12/2026.

Cada objeto de `database/seeds/*.json` lleva un `fuente` que es un **id de esta tabla**. El validador
(`validar_seeds.mjs`) falla si un `fuente` no está aquí. La columna **tipo** alimenta `origen_dato` en los CSV:
`medido` (ficha de fabricante/tienda), `estimado` (cálculo o rango de guías) y `simulado` (dato de ejemplo o tarifa de ejemplo).

## Cómo se arma el rango de peso de un objeto

- `estimado` = el peso publicado del modelo de referencia (si la ficha da el peso de las cajas de envío, se suman).
- `min` / `max` = criterio P4: se abre el rango para cubrir otros modelos del mismo tipo (más livianos o más pesados,
  p. ej. sofás de madera maciza, lavadoras de carga frontal). El modelo de referencia siempre queda dentro.
- `medidas_cm` = `[largo, ancho, alto]` del producto armado (no de la caja de envío).

## Tabla de fuentes

| id | tipo | descripción | URL |
|---|---|---|---|
| `ikea-kivik-seccional-l` | medido | IKEA KIVIK seccional de 5 plazas en L: ancho 297/257 cm, fondo 95 cm, alto 83 cm; pesos estimados por suma/rango de componentes similares y ampliación entre modelos. | https://www.ikea.com/ie/en/p/kivik-corner-sofa-5-seat-kelinge-grey-turquoise-s69443019/ |
| `westelm-seccional-u` | estimado | Seccional en U de referencia West Elm: ancho publicado 143?165 in y peso embalado 505 lb; profundidad, altura y peso por pieza aproximados para el catálogo. | https://www.westelm.com/products/harmony-u-shaped-sectional-h2508/pip-print.html |
| `ikea-lampan-mesa` | medido | IKEA LAMPAN lámpara de mesa: alto aproximado 29 cm y peso publicado 0.34 kg; otras dimensiones y rango representan modelos de mesa comunes. | https://www.ikea.com/gb/en/p/lampan-table-lamp-white-40055420/ |
| `ikea-besta-aparador` | estimado | IKEA BEST? aparador bajo: combinación publicada de 180 ? 42 ? 74 cm; peso de rango estimado por paneles y herrajes, no publicado en la guía. | https://www.ikea.com/ca/en/files/pdf/ca/9d/ca9dee11/besta-buying-guide-fy23-l1-en-3.pdf#page=7 |
| `ikea-canasta-kallax` | estimado | Cestas IKEA KALLAX de referencia alrededor de 32?35 cm por lado; peso estimado según fibras/estructura usual, no publicado en esta guía. | https://www.ikea.com/us/en/files/pdf/77/52/77523dbe/kallax_apr_2025_np.pdf#page=3 |
| `estimado-torre-computadora` | estimado | Dimensiones y peso representativos de torre de escritorio; rango P4 estimado, no hay ficha de un modelo ?nico. | https://www.techradar.com/computing/gaming-pcs/the-best-desktop-pc-in-2026 |
| `dell-monitor-24` | medido | Monitor Dell 24 pulgadas E2423H con base: 55.4 ? 17 ? 41.9 cm y 3.85 kg; rango ampliado a modelos de tamaño similar. | https://www.dell.com/en-us/shop/dell-24-monitor-e2423h/apd/210-bemm/monitors-monitor-accessories |
| `ikea-fejka-plantas` | estimado | Guía IKEA FEJKA publica plantas artificiales en maceta de 12?90 cm de alto según modelo; pesos y medidas representativos de plantas naturales con maceta son estimados P4. | https://www.ikea.com/us/en/files/pdf/9e/d1/9ed14779/outdoor-living-2022-buying-guide.pdf#page=54 |
| `flatbed-40-pies` | medido | Plataforma estándar 40 pies: largo 40 ft (1219 cm), ancho de carga 96 in (244 cm), cubierta aprox. 57 in (145 cm); carga ?til de ejemplo conservadora 25,000 kg basada en rango típico publicado 25?35 t. | https://palmerleasing.com/dimensions/ ; https://www.pandamech.com/product/3-axle-40-foot-flatbed-semi-trailer/ |
| `ikea-kivik-3` | medido | IKEA KIVIK sofá 3 plazas: 228 × 95 × 83 cm; 2 paquetes de 49.54 + 20.60 kg (≈ 70 kg). | https://www.ikea.com/gb/en/p/kivik-3-seat-sofa-frame-40519364/ |
| `ikea-kivik-2` | medido | IKEA KIVIK sofá 2 plazas: 190 × 95 × 83 cm; paquetes 40.46 + 20.20 kg (UK) y 43.60 + 23.20 kg (otro mercado), ≈ 61–67 kg. | https://www.ikea.com/gb/en/p/kivik-2-seat-sofa-frame-70519353/ |
| `ikea-hemnes-mesa` | medido | IKEA HEMNES mesa de centro 90 × 90 cm (alto 46): peso bruto 19.1–20 kg, neto 18.42 kg. | https://www.ikea.com/gb/en/p/hemnes-coffee-table-white-stain-light-brown-30413495 |
| `samsung-tv-55` | medido | Samsung 55" Crystal UHD DU8500: con base 1233 × 249 × 774 mm, 16.2 kg. Otros 55" Samsung: 11.6 kg (U8000F) a 22 kg (DU8000). | https://ee.co.uk/help/tech/device/Samsung/55InchDU8500CrystalUHD4KHDRSmartTV |
| `ikea-ekedalen` | medido | IKEA EKEDALEN mesa extensible 120–180 × 80 cm (4 personas cerrada): paquetes 18.80 + 13.80 kg (AT); 20.51 + 14.12 kg bruto (ID). | https://www.ikea.com/at/en/p/ekedalen-extendable-table-white-70340807 |
| `ikea-stefan` | medido | IKEA STEFAN silla: 42 × 49 × 90 cm, paquete 4.04 kg (tapizadas 4.5–4.6 kg). | https://www.ikea.com/lt/en/p/stefan-chair-brown-black-00211088 |
| `ikea-malm-cama` | medido | IKEA MALM cama alta 140 × 200: 209 × 156 × 100 cm; paquetes 20.20 + 17.10 kg (MA) + travesaño 3.54 kg; colchón y somier aparte. | https://www.ikea.com/ma/en/p/malm-bed-frame-high-white-s29931596/ |
| `guia-colchones` | estimado | Guía de pesos de colchón (Saatva): full/2 plazas 50–110 lb (23–50 kg) según tipo; resortes los más livianos, látex los más pesados. | https://www.saatva.com/blog/how-much-does-a-mattress-weigh/ |
| `ikea-malm-comoda` | medido | IKEA MALM cómoda 6 cajones 160 × 48 × 78 cm: 3 paquetes 33.05 + 18.57 + 18.57 kg (≈ 70 kg, India); otros mercados listan cajas sueltas de 17.55 y 35.40 kg. | https://www.ikea.com/in/en/p/malm-chest-of-6-drawers-white-70354644 |
| `ikea-kleppstad` | medido | IKEA KLEPPSTAD ropero 3 puertas 117 × 55 × 176 cm: 3 paquetes, total 75.9–80.4 kg según mercado. | https://www.ikea.com/ee/en/p/kleppstad-wardrobe-with-3-doors-white-00441758/ |
| `ikea-micke` | medido | IKEA MICKE escritorio 105 × 50 × 75 cm: paquete 28.00 kg (algunas versiones suman un 2.º paquete de 9–10 kg). | https://www.ikea.com/be/en/p/micke-desk-white-80213074/ |
| `samsung-rr20` | medido | Samsung RR20A181 refrigerador 1 puerta 192 L: 549 × 640 × 1300 mm, 36 kg neto (RR19 similar: 32 kg). | https://www.samsung.com/in/refrigerators/one-door/stylish-grand-design-one-door-192l-red-rr20a181br8-hl |
| `samsung-rt29` | medido | Samsung RT29K500JS8 refrigerador 2 puertas (congelador arriba) 300 L: 600 × 1635 × 672 mm, 56 kg neto, 61 kg embalado. | https://www.samsung.com/latin_en/refrigerators/top-mount-freezer/300l-ez-clean-steel-rt29k500js8-ap |
| `samsung-rs65` | medido | Samsung RS65R5401SL side by side 617 L: ancho 912, alto 1780, fondo 716 mm; 107 kg neto (otro side by side: 98 kg). | https://www.samsung.com/levant/refrigerators/side-by-side/rs5000rc-all-around-cooling-660l-silver-rs65r5401sl-sg/ |
| `lg-t2518` | medido | LG T2518VSAJ lavadora carga superior 18 kg: 632 × 1020 × 670 mm, 44 kg (TV2518SV7K: 45 kg). | https://www.lg.com/my/washers/lg-t2518vsaj |
| `samsung-ms23` | medido | Samsung MS23 microondas 23 L: 489 × 275 × 374 mm, 12 kg neto (13.5 kg embalado). | https://www.samsung.com/africa_en/microwave-ovens/solo/ms23-taw |
| `mabe-indurama-cocina` | medido | Cocina a gas 4 hornillas con horno: Mabe CMP6040FX1 60 × 56 × 92.5 cm, 30.5 kg (Falabella Perú); Indurama Viena 28 kg; Indurama Goya 25 kg. | https://www.falabella.com.pe/falabella-pe/product/20942072/cocina-a-gas-60cm-4-hornillas-cmp6040fx1/20942072 |
| `uhaul-cajas` | medido | U-Haul cajas de mudanza: chica 16⅜ × 12⅝ × 12⅝ in (1.5 ft³), mediana 18⅛ × 18 × 16 in (3 ft³), grande 18 × 18 × 24 in (4.5 ft³). Resistencia nominal 65 lb (29.5 kg). | https://www.uhaul.com/MovingSupplies/Boxes/Standard-Sized-Moving-Boxes/Small-Moving-Box/?id=3245 |
| `hireahelper-cajas` | estimado | Guía de tamaños de caja: todas con límite de 65 lb; recomienda no pasar de 40 lb (18 kg) por caja; libros y herramientas en caja chica. | https://www.hireahelper.com/advice/moving-boxes-size-guide/ |
| `cajas-mercado-latam` | medido | Medidas de caja de mudanza en tiendas de la región: 50 × 40 × 40 cm (Mercado Libre AR), 60 × 40 × 40 cm (Sodimac Perú, Saica en El Corte Inglés), 50 × 31 × 40 cm (IKEA DUNDERGUBBE). | https://www.sodimac.com.pe/sodimac-pe/category/cat1369040/cajas-cartones-y-strech-film/ |
| `guia-cajas-libros` | estimado | Caja de libros de 1 ft³ (12 × 12 × 12 in): guías recomiendan 30–40 lb; llena al tope 40–60 lb (U-Haul la califica hasta 65 lb). | https://www.uhaul.com/MovingSupplies/Boxes/Standard-Sized-Moving-Boxes/Book-Box?id=3161 |
| `cfr-7lb` | estimado | 41 CFR 302-7.13(d): peso constructivo de mudanza = 7 lb por pie cúbico de camión bien cargado (≈ 112 kg/m³). Promedio de enseres de hogar. | https://www.law.cornell.edu/cfr/text/41/302-7.13 |
| `p4-densidad-cajas` | estimado | Cálculo P4: peso de caja = volumen × densidad típica del contenido (ver sección «Cajas» abajo). Medidas de `uhaul-cajas` y `cajas-mercado-latam`; densidades de `guia-cajas-libros`, `cfr-7lb` y `hireahelper-cajas`. | (cálculo propio: sección «Cajas» de FUENTES.md) |
| `uhaul-10ft` | medido | U-Haul camión 10 ft: interior 9'11" × 6'3" × 6'1" (302 × 190 × 185 cm), 402 ft³ anunciados, carga máx. 2,850 lb (1,293 kg). | https://www.uhaul.com/Truck-Rentals/10ft-Moving-Truck/ |
| `uhaul-15ft` | medido | U-Haul camión 15 ft: interior 15' × 7'8" × 7'2" (457 × 234 × 218 cm), 764 ft³ (21.6 m³), carga máx. 6,385 lb (2,896 kg). | https://www.uhaul.com/Truck-Rentals/15ft-Moving-Truck/ |
| `uhaul-26ft` | medido | U-Haul camión 26 ft: interior 26'2" × 8'1" × 8'3" (798 × 246 × 251 cm), 1,682 ft³ (47.6 m³), carga máx. 12,859 lb (5,833 kg). | https://www.uhaul.com/Trucks/26ft-Moving-Truck/FN |
| `ref-uhaul-precios` | simulado | Referencia de precio de camión sin chofer: U-Haul In-Town 10 ft US$ 19.95/día, 15 ft US$ 29.95/día + US$ 0.79–1.29 por milla (≈ 0.49–0.80 por km) según plaza y fecha. | https://www.uhaul.com/Tips/Loading/Moving-Truck-Rental-Prices-U-Haul-Vs-The-Competition-33859 |
| `ref-mudanceros-hora` | simulado | Referencia de mano de obra: 2 mudanceros + camión US$ 100–200/h; cada mudancero extra US$ 50–80/h; mínimos de 2–4 h. | https://coastalmovingservices.com/budget-tips/what-is-the-average-cost-of-hiring-movers-2026/ |
| `ref-escaleras` | simulado | Recargo por escaleras: US$ 25–75 por piso (después del primero), un «piso» = 12–16 escalones. | https://www.hireahelper.com/advice/do-movers-charge-extra-for-stairs/ |
| `ref-acarreo-largo` | simulado | Recargo por acarreo largo (no se puede estacionar cerca): gratis hasta 50–75 ft; p. ej. a 150 ft, US$ 75–150 extra. | https://centennialmoving.ca/hidden-moving-fees-to-look-out-for/ |
| `plan-p2-ct005` | estimado | Regla de cálculo del equipo (CT-005): margen de volumen del 15 % aplicado una sola vez. | docs/plan-p2-datos-backend.md (sección 5) |
| `dato de ejemplo` | simulado | Valor de muestra que dejó P2; todavía **no** verificado por P4. | — |
| `estimado P4 (sin fuente directa)` | estimado | Criterio de P4 sin una fuente pública directa (se explica en este archivo). | — |

## Cajas: cómo se calcula el peso por tamaño y contenido

Dos cajas del mismo tamaño pesan distinto según lo que llevan. Por eso: **peso = volumen de la caja × densidad del contenido ya empacado** (incluye el aire entre las cosas).

| Tamaño | Medidas (cm) | Volumen | Base |
|---|---|---|---|
| chica | 42 × 32 × 32 | 0.043 m³ | U-Haul chica (1.5 ft³) |
| mediana | 50 × 40 × 40 | 0.080 m³ | caja de mudanza de tiendas de la región (se mantiene la medida de P2) |
| grande | 61 × 46 × 46 | 0.129 m³ | U-Haul grande (4.5 ft³) |

| Contenido | Densidad mín / estimada / máx (kg/m³) | De dónde sale |
|---|---|---|
| ropa (doblada) | 80 / 115 / 160 | ≈ promedio de enseres de hogar, 7 lb/ft³ = 112 kg/m³ (`cfr-7lb`); la ropa es liviana y se comprime poco en caja. |
| libros | 400 / 500 / 640 | Caja de 1 ft³ con 30–40 lb = 480–640 kg/m³ (`guia-cajas-libros`); mínimo para cajas no llenas al tope. |
| cocina (vajilla y ollas envueltas) | 125 / 190 / 275 | Estimado P4: más denso que la ropa por loza y metal, menos que libros por el papel de envolver. |
| herramientas | 200 / 300 / 450 | Estimado P4: metal con huecos; las guías las mandan a caja chica por peso (`hireahelper-cajas`). |
| varios (adornos, juguetes) | 60 / 112 / 200 | Promedio de enseres 7 lb/ft³ (`cfr-7lb`). |

Ejemplo: caja mediana con ropa = 0.080 m³ × 115 kg/m³ = **9.2 kg → 9 kg**. Caja mediana con libros = 0.080 × 500 = **40 kg**.
Los pesos se redondean a 0.5 kg.

- **Resistencia de la caja:** 65 lb ≈ **29.5 kg** (`uhaul-cajas`). Cuando el peso estimado la supera (mediana y grande con libros,
  grande con herramientas), el CSV lo marca en `supera_resistencia` y el JSON pone `requiere_2_personas: true`.
  En la vida real conviene repartir en cajas chicas; el dato sirve para que el agente no subestime el peso.
- **Caja sin contenido conocido** (`caja-chica`, `caja-mediana`, `caja-grande`): `min` = el menor y `max` = el mayor de los 5
  contenidos; `estimado` = la mediana de los 5. El backend de P2 **no usa** ese peso (marca la caja para revisión), solo el rango.

## Vehículos y tarifas

- Medidas interiores y carga útil de los camiones de mudanza U-Haul de 10, 15 y 26 pies (fichas públicas y comparables entre sí).
  Los `codigo` de P2 se mantienen (`camioneta`, `camion-3-5`, `rabon`); solo cambia el `nombre` para decir el modelo real.
- `capacidad_m3`: se usa el **menor** entre el volumen anunciado y largo × ancho × alto (criterio conservador):
  10 ft → 10.6 m³ (geométrico; U-Haul anuncia 11.4), 15 ft → 21.6 m³ (anunciado; geométrico 23.3), 26 ft → 47.6 m³ (anunciado; geométrico 49.3).
- `carga_util_kg` = carga máxima publicada (no el peso bruto del vehículo).
- **Tarifas de EJEMPLO en USD** (fórmula de P2: base + km × tarifa_km + ayudantes + pisos sin elevador, × factor de acceso):
  - `tarifa_base` (camión + chofer, ~3 h de servicio local): 150 / 250 / 400. Referencias: alquiler sin chofer US$ 20–40/día
    (`ref-uhaul-precios`) más chofer-mudancero ~US$ 35–45/h × 3 h (`ref-mudanceros-hora`).
  - `tarifa_km`: 1.10 / 1.50 / 2.20. Kilometraje de alquiler ≈ US$ 0.5–0.8/km (`ref-uhaul-precios`) más combustible y tiempo del chofer.
  - `costo_ayudante` = 90 por ayudante y servicio (≈ 3 h × US$ 30/h; rango público US$ 25–80/h, `ref-mudanceros-hora`).
  - `costo_piso_sin_elevador` = 30 por piso (`ref-escaleras`: US$ 25–75 por piso).
  - `factores_acceso`: normal 1.00 · restringido 1.10 (no se estaciona en la puerta, acarreo largo: US$ 75–150 sobre una mudanza
    local de US$ 500–1,000 ≈ +10–15 %, `ref-acarreo-largo`) · dificil 1.25 (escaleras angostas, izado o varias de las anteriores; estimado P4).
  - `ayudantes_base` 1 / 2 / 3: se alinea con las cuadrillas típicas (2 personas + camión para un depa chico, 3–4 para casa grande).
  - `redondeo` = **10 USD** en mudanza y **5 USD** en materiales. Con 50 (valor pensado para pesos mexicanos) una mudanza de
    US$ 230 podía saltar a 250 (+9 %); con 10 el error máximo es US$ 5 (≈ 2 %).
  - `margen_volumen` 0.15 (`plan-p2-ct005`); `rango_bajo` 0.10 y `rango_alto` 0.15 se mantienen (estimado P4 (sin fuente directa)).
  - Materiales: catálogo sin verificar (sigue de ejemplo); su tarifa se pasó a USD con montos de ejemplo (`tarifa_kg` 0.02 USD/kg).
