// Genera los CSV de referencia a partir de database/seeds/*.json (el JSON es la única fuente de verdad).
// Uso: node docs/p4-producto-demo/datos_referencia/exportar_csv.mjs
// Salida: CSV con separador coma, UTF-8 con BOM (para que Excel muestre las tildes).
import fs from 'node:fs';
import path from 'node:path';
import { AQUI, leerJson, archivosCatalogo, leerFuentes } from './comun.mjs';

const RESISTENCIA_CAJA_KG = 29.5; // 65 lb, ver FUENTES.md (uhaul-cajas)
const fuentes = leerFuentes();

const celda = (v) => {
  if (v === null || v === undefined) return '';
  const s = String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
const n = (x, d = 3) => (x === null || x === undefined ? '' : Number(Number(x).toFixed(d)));
const origen = (id) => fuentes.get(id)?.tipo ?? 'simulado';
const url = (id) => fuentes.get(id)?.url ?? '';

function escribir(nombre, columnas, filas) {
  const lineas = [columnas.join(','), ...filas.map((f) => columnas.map((c) => celda(f[c])).join(','))];
  fs.writeFileSync(path.join(AQUI, nombre), '﻿' + lineas.join('\r\n') + '\r\n', 'utf8');
  console.log(`${nombre}: ${filas.length} filas`);
}

// 1) Catálogo de objetos (todos los catálogos)
const objetos = [];
for (const archivo of archivosCatalogo()) {
  const cat = leerJson(archivo);
  for (const it of cat.items) {
    const fuente = it.fuente ?? cat.fuente;
    const [l, a, h] = it.medidas_cm;
    objetos.push({
      tipo_servicio: cat.tipo_servicio, codigo: it.codigo, nombre: it.nombre, categoria: it.categoria,
      contenido: it.contenido ?? '', largo_cm: l, ancho_cm: a, alto_cm: h, volumen_m3: n((l * a * h) / 1e6, 4),
      peso_min_kg: it.peso_unitario_kg.min, peso_estimado_kg: it.peso_unitario_kg.estimado, peso_max_kg: it.peso_unitario_kg.max,
      requiere_2_personas: it.requiere_2_personas ? 'si' : 'no',
      origen_dato: origen(fuente), fuente, fuente_url: url(fuente), _item: it,
    });
  }
}
escribir('catalogo_objetos.csv',
  ['tipo_servicio', 'codigo', 'nombre', 'categoria', 'contenido', 'largo_cm', 'ancho_cm', 'alto_cm', 'volumen_m3',
    'peso_min_kg', 'peso_estimado_kg', 'peso_max_kg', 'requiere_2_personas', 'origen_dato', 'fuente', 'fuente_url'],
  objetos);

// 2) Pesos de cajas por tamaño y contenido
const tamano = (codigo) => (codigo.match(/^caja-(chica|mediana|grande)/) || [])[1] ?? '';
const cajas = objetos
  .filter((o) => o.categoria === 'cajas')
  .map((o) => ({
    ...o,
    tamano: tamano(o.codigo),
    contenido: o.contenido || 'desconocido',
    densidad_estimada_kg_m3: o.volumen_m3 ? Math.round(o.peso_estimado_kg / o.volumen_m3) : '',
    supera_resistencia: o.peso_estimado_kg > RESISTENCIA_CAJA_KG ? 'si' : 'no',
  }));
escribir('pesos_cajas.csv',
  ['codigo', 'nombre', 'tamano', 'contenido', 'largo_cm', 'ancho_cm', 'alto_cm', 'volumen_m3', 'densidad_estimada_kg_m3',
    'peso_min_kg', 'peso_estimado_kg', 'peso_max_kg', 'supera_resistencia', 'requiere_2_personas', 'origen_dato', 'fuente', 'fuente_url'],
  cajas);

// 3) Vehículos
const tarifas = leerJson('tarifas.json');
const monedaMudanza = tarifas.find((t) => t.tipo_servicio === 'mudanza')?.moneda ?? '';
const vehiculos = leerJson('vehiculos.json').map((v) => {
  const [l, a, h] = v.dimensiones_interiores_cm;
  return {
    codigo: v.codigo, nombre: v.nombre, largo_interior_cm: l, ancho_interior_cm: a, alto_interior_cm: h,
    volumen_geometrico_m3: n((l * a * h) / 1e6, 2), capacidad_m3: v.capacidad_m3, carga_util_kg: v.carga_util_kg,
    ayudantes_base: v.ayudantes_base, orden: v.orden, tarifa_base: v.tarifa_base, tarifa_km: v.tarifa_km, moneda: monedaMudanza,
    origen_dato: origen(v.fuente), origen_tarifa: 'simulado', fuente: v.fuente, fuente_url: url(v.fuente),
  };
});
escribir('vehiculos.csv',
  ['codigo', 'nombre', 'largo_interior_cm', 'ancho_interior_cm', 'alto_interior_cm', 'volumen_geometrico_m3', 'capacidad_m3',
    'carga_util_kg', 'ayudantes_base', 'orden', 'tarifa_base', 'tarifa_km', 'moneda', 'origen_dato', 'origen_tarifa', 'fuente', 'fuente_url'],
  vehiculos);

// 4) Condiciones que cambian el precio
const CONCEPTOS = [
  ['costo_ayudante', 'moneda por ayudante y servicio', 'Se suma una vez por cada ayudante (los base del vehículo más los extra).', 'ref-mudanceros-hora'],
  ['costo_piso_sin_elevador', 'moneda por piso', 'Se suma por cada piso sin elevador (origen + destino).', 'ref-escaleras'],
  ['tarifa_kg', 'moneda por kg', 'Solo en servicios que cobran por peso (materiales).', 'estimado P4 (sin fuente directa)'],
  ['factor_servicio', 'multiplicador', 'Multiplica el total del servicio (1 = sin ajuste).', 'estimado P4 (sin fuente directa)'],
  ['margen_volumen', 'fracción', 'Se suma al volumen una sola vez antes de elegir vehículo.', 'plan-p2-ct005'],
  ['rango_bajo', 'fracción', 'Precio mínimo del rango = precio × (1 − rango_bajo).', 'estimado P4 (sin fuente directa)'],
  ['rango_alto', 'fracción', 'Precio máximo del rango = precio × (1 + rango_alto).', 'estimado P4 (sin fuente directa)'],
  ['redondeo', 'moneda', 'El precio final se redondea a múltiplos de este valor.', 'estimado P4 (sin fuente directa)'],
];
const condiciones = [];
for (const t of tarifas) {
  for (const [clave, unidad, aplica, fuente] of CONCEPTOS) {
    condiciones.push({ tipo_servicio: t.tipo_servicio, concepto: clave, valor: t[clave], unidad: unidad.replace('moneda', t.moneda),
      // Los montos en dinero son de EJEMPLO (simulado); las fracciones y factores siguen el tipo de su fuente.
      como_se_aplica: aplica, origen_dato: unidad.startsWith('moneda') ? 'simulado' : origen(fuente), fuente });
  }
  for (const [acceso, factor] of Object.entries(t.factores_acceso)) {
    const fuente = acceso === 'restringido' ? 'ref-acarreo-largo' : 'estimado P4 (sin fuente directa)';
    condiciones.push({ tipo_servicio: t.tipo_servicio, concepto: `factor_acceso_${acceso}`, valor: factor, unidad: 'multiplicador',
      como_se_aplica: `Multiplica el total cuando el acceso es "${acceso}".`, origen_dato: origen(fuente), fuente });
  }
}
for (const v of vehiculos) {
  condiciones.push({ tipo_servicio: 'mudanza', concepto: `tarifa_base_${v.codigo}`, valor: v.tarifa_base, unidad: monedaMudanza,
    como_se_aplica: 'Monto fijo del vehículo elegido (camión + chofer).', origen_dato: 'simulado', fuente: 'ref-uhaul-precios' });
  condiciones.push({ tipo_servicio: 'mudanza', concepto: `tarifa_km_${v.codigo}`, valor: v.tarifa_km, unidad: `${monedaMudanza} por km`,
    como_se_aplica: 'Se multiplica por la distancia del recorrido.', origen_dato: 'simulado', fuente: 'ref-uhaul-precios' });
}
escribir('condiciones_precio.csv',
  ['tipo_servicio', 'concepto', 'valor', 'unidad', 'como_se_aplica', 'origen_dato', 'fuente'], condiciones);
