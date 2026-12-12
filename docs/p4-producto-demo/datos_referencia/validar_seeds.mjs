// Valida database/seeds/*.json contra el formato de P2 (backend/app/seed.py) y las reglas de P4.
// Uso: node docs/p4-producto-demo/datos_referencia/validar_seeds.mjs   (sale con código 1 si hay errores)
import fs from 'node:fs';
import path from 'node:path';
import { SEEDS, leerFuentes, archivosCatalogo } from './comun.mjs';

const errores = [];
const avisos = [];
const err = (donde, msg) => errores.push(`${donde}: ${msg}`);
const KEBAB = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const TOLERANCIA_M3 = 0.15;

let fuentes;
try { fuentes = leerFuentes(); } catch (e) { err('FUENTES.md', `no se pudo leer (${e.message})`); fuentes = new Map(); }
if (!fuentes.size) err('FUENTES.md', 'no tiene ninguna fuente en la tabla');

function leer(nombre) {
  try { return JSON.parse(fs.readFileSync(path.join(SEEDS, nombre), 'utf8')); }
  catch (e) { err(nombre, `JSON inválido o ausente (${e.message})`); return null; }
}
const esNum = (x) => typeof x === 'number' && Number.isFinite(x);
function soloCampos(donde, obj, permitidos, obligatorios) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return err(donde, 'debe ser un objeto');
  for (const k of Object.keys(obj)) if (!permitidos.includes(k)) err(donde, `campo no permitido "${k}" (P2 usa extra="forbid")`);
  for (const k of obligatorios) if (!(k in obj)) err(donde, `falta el campo "${k}"`);
}
function tresPositivos(donde, campo, v) {
  if (!Array.isArray(v) || v.length !== 3 || !v.every((x) => esNum(x) && x >= 0.1 && x <= 2000)) err(donde, `${campo} debe ser [largo, ancho, alto] con valores entre 0.1 y 2000 cm`);
}
function fuenteExiste(donde, id) {
  if (typeof id !== 'string' || !id.trim()) return err(donde, 'fuente vacía');
  if (!fuentes.has(id)) err(donde, `fuente "${id}" no está en FUENTES.md`);
}

// tipos_servicio.json
const tipos = leer('tipos_servicio.json') ?? [];
const codigosTipo = new Set();
tipos.forEach((t, i) => {
  const d = `tipos_servicio.json[${i}]`;
  soloCampos(d, t, ['codigo', 'nombre', 'modo_tarifa', 'activo'], ['codigo', 'nombre']);
  if (!/^[a-z_]+$/.test(t.codigo ?? '')) err(d, `codigo "${t.codigo}" debe ser minúsculas y _`);
  if (t.modo_tarifa && !['volumen', 'peso'].includes(t.modo_tarifa)) err(d, 'modo_tarifa debe ser volumen o peso');
  if (codigosTipo.has(t.codigo)) err(d, `codigo repetido ${t.codigo}`);
  codigosTipo.add(t.codigo);
});

// vehiculos.json
const vehiculos = leer('vehiculos.json') ?? [];
const CAMPOS_V = ['codigo', 'nombre', 'dimensiones_interiores_cm', 'capacidad_m3', 'carga_util_kg', 'tarifa_base', 'tarifa_km', 'ayudantes_base', 'orden', 'fuente'];
const codV = new Set(); const ordenes = new Set();
vehiculos.forEach((v, i) => {
  const d = `vehiculos.json[${v?.codigo ?? i}]`;
  soloCampos(d, v, CAMPOS_V, CAMPOS_V);
  if (!KEBAB.test(v.codigo ?? '')) err(d, 'codigo debe ser kebab-case');
  if (codV.has(v.codigo)) err(d, 'codigo repetido'); codV.add(v.codigo);
  if (ordenes.has(v.orden)) err(d, 'orden repetido'); ordenes.add(v.orden);
  if (!Number.isInteger(v.orden)) err(d, 'orden debe ser entero');
  if (!Number.isInteger(v.ayudantes_base) || v.ayudantes_base < 0) err(d, 'ayudantes_base debe ser entero ≥ 0');
  tresPositivos(d, 'dimensiones_interiores_cm', v.dimensiones_interiores_cm);
  for (const c of ['capacidad_m3', 'carga_util_kg']) if (!esNum(v[c]) || v[c] <= 0) err(d, `${c} debe ser > 0`);
  for (const c of ['tarifa_base', 'tarifa_km']) if (!esNum(v[c]) || v[c] < 0) err(d, `${c} debe ser ≥ 0`);
  if (Array.isArray(v.dimensiones_interiores_cm) && esNum(v.capacidad_m3) && v.codigo !== 'camion-plataforma') {
    const geo = v.dimensiones_interiores_cm.reduce((a, b) => a * b, 1) / 1e6;
    const dif = Math.abs(v.capacidad_m3 - geo) / geo;
    if (dif > TOLERANCIA_M3) err(d, `capacidad_m3 ${v.capacidad_m3} difiere ${(dif * 100).toFixed(1)} % de largo×ancho×alto (${geo.toFixed(2)} m³); máx ±15 %`);
  }
  fuenteExiste(d, v.fuente);
});
const porOrden = [...vehiculos].sort((a, b) => a.orden - b.orden);
for (let i = 1; i < porOrden.length; i++) {
  if (porOrden[i].capacidad_m3 <= porOrden[i - 1].capacidad_m3 || porOrden[i].carga_util_kg <= porOrden[i - 1].carga_util_kg)
    err('vehiculos.json', `"${porOrden[i].codigo}" (orden ${porOrden[i].orden}) debería ser más grande que "${porOrden[i - 1].codigo}"`);
}

// tarifas.json
const tarifas = leer('tarifas.json') ?? [];
const CAMPOS_T = ['tipo_servicio', 'moneda', 'costo_ayudante', 'costo_piso_sin_elevador', 'tarifa_kg', 'factor_servicio', 'margen_volumen', 'rango_bajo', 'rango_alto', 'redondeo', 'factores_acceso'];
tarifas.forEach((t, i) => {
  const d = `tarifas.json[${t?.tipo_servicio ?? i}]`;
  soloCampos(d, t, CAMPOS_T, CAMPOS_T);
  if (!codigosTipo.has(t.tipo_servicio)) err(d, `tipo_servicio "${t.tipo_servicio}" no está en tipos_servicio.json`);
  if (!/^[A-Z]{3}$/.test(t.moneda ?? '')) err(d, 'moneda debe ser ISO 4217 de 3 letras (p. ej. USD)');
  for (const c of ['costo_ayudante', 'costo_piso_sin_elevador', 'tarifa_kg', 'margen_volumen', 'rango_alto']) if (!esNum(t[c]) || t[c] < 0) err(d, `${c} debe ser ≥ 0`);
  for (const c of ['factor_servicio', 'redondeo']) if (!esNum(t[c]) || t[c] <= 0) err(d, `${c} debe ser > 0`);
  if (!esNum(t.rango_bajo) || t.rango_bajo < 0 || t.rango_bajo >= 1) err(d, 'rango_bajo debe estar en [0, 1)');
  const fa = t.factores_acceso;
  if (!fa || typeof fa !== 'object') err(d, 'factores_acceso debe ser un objeto');
  else {
    if (!('normal' in fa)) err(d, 'factores_acceso debe incluir "normal"');
    for (const [k, v] of Object.entries(fa)) if (!esNum(v) || v <= 0) err(d, `factores_acceso.${k} debe ser > 0`);
  }
  if (t.moneda === 'USD' && t.redondeo > 20) avisos.push(`${d}: redondeo ${t.redondeo} USD es grueso para precios de mudanza local`);
});

// catalogo_*.json
const CAMPOS_ITEM = ['codigo', 'nombre', 'categoria', 'contenido', 'medidas_cm', 'peso_unitario_kg', 'requiere_2_personas', 'sinonimos', 'fuente'];
let totalItems = 0; let conFuentePropia = 0;
for (const archivo of archivosCatalogo()) {
  const cat = leer(archivo);
  if (!cat) continue;
  soloCampos(archivo, cat, ['tipo_servicio', 'fuente', 'nota', 'items'], ['tipo_servicio', 'items']);
  if (!codigosTipo.has(cat.tipo_servicio)) err(archivo, `tipo_servicio "${cat.tipo_servicio}" no está en tipos_servicio.json`);
  const fuenteArchivo = cat.fuente ?? 'dato de ejemplo';
  fuenteExiste(`${archivo} (fuente del archivo)`, fuenteArchivo);
  const codigos = new Set();
  (cat.items ?? []).forEach((it, i) => {
    const d = `${archivo}[${it?.codigo ?? i}]`;
    totalItems++;
    soloCampos(d, it, CAMPOS_ITEM, ['codigo', 'nombre', 'categoria', 'medidas_cm', 'peso_unitario_kg']);
    if (!KEBAB.test(it.codigo ?? '')) err(d, 'codigo debe ser kebab-case (minúsculas, números y guiones)');
    if (codigos.has(it.codigo)) err(d, 'codigo repetido'); codigos.add(it.codigo);
    if (typeof it.nombre !== 'string' || !it.nombre.trim()) err(d, 'nombre vacío');
    if (typeof it.categoria !== 'string' || !it.categoria.trim()) err(d, 'categoria vacía');
    if ('contenido' in it && it.contenido !== null && typeof it.contenido !== 'string') err(d, 'contenido debe ser texto');
    if ('requiere_2_personas' in it && typeof it.requiere_2_personas !== 'boolean') err(d, 'requiere_2_personas debe ser true/false');
    if ('sinonimos' in it && (!Array.isArray(it.sinonimos) || !it.sinonimos.every((s) => typeof s === 'string'))) err(d, 'sinonimos debe ser lista de textos');
    tresPositivos(d, 'medidas_cm', it.medidas_cm);
    const p = it.peso_unitario_kg;
    soloCampos(`${d}.peso_unitario_kg`, p, ['min', 'estimado', 'max'], ['estimado']);
    if (p && typeof p === 'object') {
      if (!esNum(p.estimado) || p.estimado < 0.01 || p.estimado > 5000) err(d, 'peso estimado debe estar entre 0.01 y 5000 kg');
      if (p.min != null && (!esNum(p.min) || p.min < 0.01 || p.min > 5000)) err(d, 'peso min debe estar entre 0.01 y 5000 kg');
      if (p.max != null && (!esNum(p.max) || p.max < 0.01 || p.max > 5000)) err(d, 'peso max debe estar entre 0.01 y 5000 kg');
      if (p.min != null && p.min > p.estimado) err(d, `peso min ${p.min} > estimado ${p.estimado}`);
      if (p.max != null && p.max < p.estimado) err(d, `peso max ${p.max} < estimado ${p.estimado}`);
    }
    if (it.fuente !== undefined) { conFuentePropia++; fuenteExiste(d, it.fuente); }
  });
}

// Todos los objetos deben caber longitudinalmente en al menos un vehículo. Para
// plataformas abiertas se considera la longitud útil de la cubierta (12.19 m).
for (const archivo of archivosCatalogo()) {
  const cat = leer(archivo);
  if (!cat) continue;
  for (const it of cat.items ?? []) {
    if (!Array.isArray(it.medidas_cm)) continue;
    const largoMayor = Math.max(...it.medidas_cm);
    if (!vehiculos.some((v) => Array.isArray(v.dimensiones_interiores_cm) && largoMayor <= Math.max(...v.dimensiones_interiores_cm)))
      err(`${archivo}[${it.codigo}]`, `dimensión mayor ${largoMayor} cm no cabe en ningún vehículo`);
  }
}

for (const a of avisos) console.log(`AVISO  ${a}`);
if (errores.length) {
  for (const e of errores) console.log(`ERROR  ${e}`);
  console.log(`\nFALLA: ${errores.length} error(es).`);
  process.exit(1);
}
console.log(`OK: ${tipos.length} tipos de servicio, ${vehiculos.length} vehículos, ${tarifas.length} tarifas, ` +
  `${totalItems} objetos de catálogo (${conFuentePropia} con fuente propia), ${fuentes.size} fuentes en FUENTES.md.`);
