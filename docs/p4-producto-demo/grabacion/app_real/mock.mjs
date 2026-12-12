import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, '../../../..');
const csv = readFileSync(resolve(repo, 'docs/p4-producto-demo/casos_demo/inventario_referencia.csv'), 'utf8').trim().split(/\r?\n/);
const headers = csv.shift().split(',');
const rows = csv.map(line => Object.fromEntries(line.split(',').map((v, i) => [headers[i], v])));
const num = v => v === '' ? null : Number(v);
const item = r => ({ id: r.objeto_ref, nombre: r.nombre, cantidad: Number(r.cantidad), icono: r.catalogo_id.includes('sofa') ? '🛋️' : r.catalogo_id.includes('caja') ? '📦' : '📦', volumen_m3: num(r.largo_cm) * num(r.ancho_cm) * num(r.alto_cm) / 1e6, medidas_cm: [num(r.largo_cm), num(r.ancho_cm), num(r.alto_cm)], peso_unitario_kg: { min: num(r.peso_min_kg), estimado: num(r.peso_estimado_kg), max: num(r.peso_max_kg) }, catalogo_id: r.catalogo_id, grupo_id: r.grupo_id, confianza: 96, requiere_aclaracion: false, requiere_revision: r.requiere_revision === 'si' });
// Cálculo igual al de la maqueta (grabacion/maqueta/index.html, cotizar()): tarifas de ejemplo en USD.
const VEH = JSON.parse(readFileSync(resolve(here, '../maqueta/datos/vehiculos.json'), 'utf8')).sort((a, b) => a.orden - b.orden);
const TAR = JSON.parse(readFileSync(resolve(here, '../maqueta/datos/tarifas.json'), 'utf8')).find(t => t.tipo_servicio === 'mudanza');
const SUPUESTOS = { km: 12, piso_sin_elevador: true, acceso: 'normal' };
function cotizar(m3, kg) {
  const vol = m3 * (1 + TAR.margen_volumen);
  const v = VEH.find(x => x.capacidad_m3 >= vol && x.carga_util_kg >= kg) || VEH[VEH.length - 1];
  let base = v.tarifa_base + SUPUESTOS.km * v.tarifa_km + v.ayudantes_base * TAR.costo_ayudante + (SUPUESTOS.piso_sin_elevador ? TAR.costo_piso_sin_elevador : 0) + kg * TAR.tarifa_kg;
  base *= TAR.factor_servicio * TAR.factores_acceso[SUPUESTOS.acceso];
  const r = x => Math.round(x / TAR.redondeo) * TAR.redondeo;
  return { vehiculo_recomendado: v.nombre, capacidad_vehiculo_m3: v.capacidad_m3, ayudantes: v.ayudantes_base, precio: { min: r(base * (1 - TAR.rango_bajo)), max: r(base * (1 + TAR.rango_alto)), moneda: TAR.moneda } };
}
const state = new Map();
const wait = ms => new Promise(r => setTimeout(r, ms));
export async function mockRoute(route) {
  const req = route.request(), url = new URL(req.url()), path = url.pathname;
  let data = {};
  if (path.endsWith('/tipos-servicio')) data = [{ codigo: 'mudanza', nombre: 'Mudanza' }];
  else if (path.endsWith('/catalogo')) data = rows.filter(r => r.caso === 'c1' && r.intento === '1').map(item);
  else if (path === '/api/cotizaciones' && req.method() === 'POST') { const id = `COT-DEMO-${state.size + 1}`; state.set(id, { count: 0 }); data = { cotizacion_id: id }; }
  else if (path.includes('/analizar')) {
    const id = decodeURIComponent(path.split('/')[4]), form = await req.postDataBuffer();
    const body = form.toString('latin1'), filename = body.match(/filename="([^"]+)"/)?.[1] || '';
    const c = filename.startsWith('c1-') ? 'c1' : filename.startsWith('c2-') ? 'c2' : 'c3';
    const found = rows.filter(r => r.caso === c && r.foto === filename);
    const n = (state.get(id)?.count || 0) + 1; state.get(id).count = n;
    let items = found.map(item), actions = [];
    if (c === 'c1' && filename.includes('-i2-')) items = [];
    if (c === 'c2' && filename.includes('-i1-')) { items = items.slice(0, 1); items[0].requiere_aclaracion = true; actions = [{ id: 'action-c2-photo', objeto_id: items[0].id }]; }
    if (c === 'c3' && filename.includes('-i1-')) { items = items.map(x => x.id === 'C3-CAJAS' ? { ...x, requiere_aclaracion: true } : x); actions = [{ id: 'action-c3-boxes', objeto_id: 'C3-CAJAS' }]; }
    data = { request_id: `mock-${id}-${n}`, objetos: items, acciones_requeridas: actions };
  } else if (path.endsWith('/responder')) {
    const id = decodeURIComponent(path.split('/')[4]);
    data = { request_id: `mock-${id}-respuesta`, objetos: rows.filter(r => r.caso === 'c3' && r.intento === '2').map(item), acciones_requeridas: [] };
  } else if (path.endsWith('/confirmar')) {
    const id = decodeURIComponent(path.split('/')[4]), dataReq = JSON.parse(req.postData() || '{}');
    const inv = dataReq.inventario || [];
    state.get(id).inventory = inv;
    data = { request_id: `mock-${id}-confirmado`, inventario: inv.map((v, i) => ({ ...v, id: v.id || `obj-${i}`, catalogo_id: v.catalogo_id || 'C3-SOFA', nombre: v.nombre, cantidad: v.cantidad, volumen_m3: rows.find(r => r.objeto_ref === v.id) ? item(rows.find(r => r.objeto_ref === v.id)).volumen_m3 : .08, peso_kg: v.peso_unitario_kg?.estimado ?? 15, icono: '📦' })) };
  } else if (/\/cotizaciones\/[^/]+\/pdf$/.test(path)) { await route.fulfill({ status: 200, contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n% Demo PDF generado con datos de referencia\n%%EOF') }); return; }
  else if (path.endsWith('/caso')) data = { caso_id: 'CASO-DEMO-001' };
  else if (/\/cotizaciones\/[^/]+$/.test(path)) { const id = path.split('/').at(-1); const inv = state.get(id)?.inventory || []; const vol = inv.reduce((s, x) => s + ((x.medidas_cm || [50,40,40]).reduce((a,b) => a*b,1)/1e6) * x.cantidad, 0); const kg = inv.reduce((s,x) => s + (x.peso_unitario_kg?.estimado || 0) * x.cantidad, 0); data = { cotizacion_id: id, estado: 'completed', creado_en: 'Hoy', calculo: { volumen_m3: Number(vol.toFixed(2)), peso_estimado_kg: kg, ...cotizar(vol, kg) }, inventario: inv.map(x => ({ id:x.id, nombre:x.nombre, cantidad:x.cantidad, icono:'📦', volumen_m3:(x.medidas_cm || [50,40,40]).reduce((a,b)=>a*b,1)/1e6, peso_kg:x.peso_unitario_kg?.estimado || 0, catalogo_id:x.catalogo_id })) }; }
  if (/\/cotizaciones\/[^/]+$/.test(path) && data.calculo?.precio) data.precio = data.calculo.precio;
  await wait(900 + Math.floor(Math.random() * 500));
  await route.fulfill({ status: 200, contentType: 'application/json; charset=utf-8', body: JSON.stringify(data) });
}

export const mockDelay = 900;
