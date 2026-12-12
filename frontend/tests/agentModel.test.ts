// INT-004 — pruebas de lógica del modelo del agente (node:test; sin dependencias nuevas). Ejecutar: `npm test` (Node ≥ 22.18, o 22.6+ con --experimental-strip-types).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  actionQueue, quantityNotes, addCatalogLine, blockingActions, boxesText, buildAnswer, buildConfirmPayload, canSendPhoto, changeQuantity, createKeyring, draftFromSession, draftTotals,
  emptyTrasladoForm, missingData, setUserData, userDataProblem, formToTraslado, friendlyError, groupIdForArea, mergeSimulated, parseCatalogItem, parseSession, pendingBoxCount, photoFormatProblem, photoRoom, removeLine,
  resolveBackendUrl, sameTraslado, type EvidenceArea, type Json,
} from '../src/agentModel.ts'

const fixture: Json = JSON.parse(readFileSync(new URL('./fixtures/estado_mock_sala_cajas.json', import.meta.url), 'utf-8'))  // respuesta REAL de GET /estado con el Mock (sala_cajas)
const session = () => parseSession(structuredClone(fixture))

// --- 7.1 Confirmación completa: el 422 `confirmacion_degrada_datos` (categoría omitida) ni se reproduce ---------------------------------

test('el payload de confirmación conserva categoría, contenido, ids, grupo, medidas, pesos y procedencias de TODOS los objetos', () => {
  const s = session()
  const payload = buildConfirmPayload(draftFromSession(s))
  assert.equal(payload.confirmado, true)
  assert.deepEqual(payload.ids_eliminados, [])
  assert.equal(payload.inventario.length, fixture.inventario.length)
  fixture.inventario.forEach((original: Json, i: number) => assert.deepEqual(payload.inventario[i], original, `objeto ${original.id} idéntico al devuelto por el servidor`))
  for (const o of payload.inventario) assert.ok(o.categoria, `${o.id} conserva su categoría (antes se enviaba omitida → 422)`)
})

test('contenido reconocido, peso con rango y origen se conservan; un peso desconocido sigue siendo null (no 0)', () => {
  const raw = structuredClone(fixture)
  raw.inventario[3] = { ...raw.inventario[3], contenido: 'libros', peso_unitario_kg: { min: 8, estimado: 12, max: 16 }, origen_peso: 'catalogo', requiere_revision: false }
  const payload = buildConfirmPayload(draftFromSession(parseSession(raw)))
  assert.equal(payload.inventario[3].contenido, 'libros')
  assert.deepEqual(payload.inventario[3].peso_unitario_kg, { min: 8, estimado: 12, max: 16 })
  assert.equal(payload.inventario[3].origen_peso, 'catalogo')
  assert.equal(payload.inventario[1].peso_unitario_kg, null, 'la mesa no tiene peso conocido: sigue null')
  assert.equal(payload.inventario[1].origen_peso, 'desconocido')
  assert.deepEqual(payload.inventario[0].peso_unitario_kg, fixture.inventario[0].peso_unitario_kg, 'el peso de catálogo del sofá no se toca')
})

test('editar la cantidad solo cambia `cantidad`; el resto del objeto queda igual', () => {
  const d = changeQuantity(draftFromSession(session()), 'obj-004', -2)
  const payload = buildConfirmPayload(d)
  assert.equal(payload.inventario[3].cantidad, 3)
  assert.deepEqual({ ...payload.inventario[3], cantidad: 5 }, fixture.inventario[3])
  assert.equal(buildConfirmPayload(changeQuantity(d, 'obj-004', -10)).inventario[3].cantidad, 1, 'mínimo 1')
})

test('ids_eliminados solo contiene objetos quitados a propósito; un objeto nuevo descartado no se lista', () => {
  let d = draftFromSession(session())
  d = removeLine(d, 'obj-003')
  const item = parseCatalogItem({ id: 'silla-oficina', nombre: 'Silla de oficina', categoria: 'oficina', contenido: null, medidas_cm: [60, 60, 100], peso_unitario_kg: { min: 8, estimado: 10, max: 12 } })
  d = addCatalogLine(d, item, 'nuevo-1')
  d = removeLine(addCatalogLine(d, parseCatalogItem({ id: 'lampara', nombre: 'Lámpara', categoria: 'sala', medidas_cm: [30, 30, 150], peso_unitario_kg: { min: null, estimado: 3, max: null } }), 'nuevo-2'), 'nuevo-2')
  const payload = buildConfirmPayload(d)
  assert.deepEqual(payload.ids_eliminados, ['obj-003'])
  assert.deepEqual(payload.inventario.map((o: Json) => o.id), ['obj-001', 'obj-002', 'obj-004', null], 'el objeto eliminado no va; el nuevo va SIN id')
  assert.equal(payload.inventario[3].catalogo_id, 'silla-oficina')
  assert.equal(payload.inventario[3].origen_peso, 'catalogo')
  assert.deepEqual(payload.inventario[3].peso_unitario_kg, { min: 8, estimado: 10, max: 12 })
})

test('agregar un artículo ya presente suma 1 a su línea en vez de duplicarla', () => {
  const d = addCatalogLine(draftFromSession(session()), parseCatalogItem({ id: 'caja-mediana', nombre: 'Caja mediana', categoria: 'cajas', medidas_cm: [50, 40, 40], peso_unitario_kg: { min: 5, estimado: 10, max: 20 } }), 'x')
  assert.equal(d.lines.length, 4)
  assert.equal(d.lines.find((l) => l.obj.id === 'obj-004')?.obj.cantidad, 6)
})

test('totales: un peso desconocido no se suma como cero oculto (se cuenta aparte)', () => {
  const t = draftTotals(draftFromSession(session()))
  assert.ok(t.unknownWeight >= 1)
  assert.ok(t.volumeM3 > 0)
})

// --- 6.1 Cantidad de cajas ---------------------------------------------------------------------------------------------------------

test('una línea de 5 cajas cuenta 5, no 1; singular y plural', () => {
  const s = session()
  assert.equal(s.objetos.find((o) => o.id === 'obj-004')?.cantidad, 5)
  assert.equal(pendingBoxCount(s), 5)
  assert.equal(boxesText(5), '5 cajas cerradas')
  assert.equal(boxesText(1), '1 caja cerrada')
})

test('varias líneas de cajas se suman; sin acción de contenido no se cuentan cajas', () => {
  const raw = structuredClone(fixture)
  raw.inventario.push({ ...raw.inventario[3], id: 'obj-005', cantidad: 2 })
  raw.acciones_pendientes.push({ ...raw.acciones_pendientes[0], id: 'act-009', objeto_id: 'obj-005' })
  assert.equal(pendingBoxCount(parseSession(raw)), 7)
  raw.acciones_pendientes = []
  assert.equal(pendingBoxCount(parseSession(raw)), 0)
})

test('dos acciones sobre el mismo objeto no cuentan sus cajas dos veces', () => {
  const raw = structuredClone(fixture)
  raw.acciones_pendientes.push({ ...raw.acciones_pendientes[0], id: 'act-010', tipo: 'confirmar_contenido' })
  assert.equal(pendingBoxCount(parseSession(raw)), 5)
})

// --- 7.4 Acciones pendientes -------------------------------------------------------------------------------------------------------

test('las acciones del backend se conservan con id, grupo, objeto, tipo, pregunta y métodos', () => {
  const s = session()
  assert.equal(s.acciones.length, 2)
  const [cajas, mesa] = s.acciones
  assert.deepEqual([cajas.id, cajas.objetoId, cajas.grupoId, cajas.tipo, cajas.bloquea], ['act-001', 'obj-004', 'area-1', 'confirmar_contenido', true])
  assert.equal(cajas.pregunta, '¿Qué contienen las 5 cajas cerradas?')
  assert.deepEqual(cajas.metodos, ['descripcion', 'fotografia', 'peso_manual', 'desconocido'])
  assert.deepEqual([mesa.tipo, mesa.bloquea], ['confirmar_peso', false])
})

test('las preguntas bloqueantes van primero; las opcionales no bloquean pero se ofrecen', () => {
  const s = session()
  assert.deepEqual(blockingActions(s).map((a) => a.id), ['act-001'])
  assert.deepEqual(actionQueue(s).map((a) => a.id), ['act-001', 'act-002'])
  const raw = structuredClone(fixture); raw.acciones_pendientes.reverse()
  assert.equal(actionQueue(parseSession(raw))[0].id, 'act-001')
})

test('confirmar_cantidad no es una pregunta para /responder: se muestra como aviso y se resuelve al confirmar el inventario', () => {
  const raw = structuredClone(fixture)
  raw.acciones_pendientes.push({ id: 'act-003', objeto_id: null, grupo_id: 'area-1', tipo: 'confirmar_cantidad', pregunta: 'La segunda foto muestra 4 objetos que ya estaban en la primera…', metodos_permitidos: ['descripcion', 'desconocido'], bloquea_cotizacion: false })
  const s = parseSession(raw)
  assert.deepEqual(actionQueue(s).map((a) => a.id), ['act-001', 'act-002'])
  assert.deepEqual(quantityNotes(s).map((a) => a.id), ['act-003'])
  assert.equal(s.acciones.length, 3, 'la acción sigue en la sesión (no se pierde)')
})

test('requiere_revision NO crea una pregunta: sin acciones pendientes no hay cola', () => {
  const raw = structuredClone(fixture); raw.acciones_pendientes = []
  const s = parseSession(raw)
  assert.ok(s.objetos.some((o) => o.requiere_revision))
  assert.equal(actionQueue(s).length, 0)
})

test('varias acciones de un mismo objeto se conservan todas', () => {
  const raw = structuredClone(fixture)
  raw.acciones_pendientes.push({ ...raw.acciones_pendientes[0], id: 'act-020', tipo: 'confirmar_peso' }, { ...raw.acciones_pendientes[0], id: 'act-021', tipo: 'confirmar_medidas' })
  assert.equal(parseSession(raw).acciones.filter((a) => a.objetoId === 'obj-004').length, 3)
})

// --- 5.4 / 6.2 Aclaración textual: endpoint y cuerpo correctos, sin fotografía -------------------------------------------------------

test('una descripción se envía como cuerpo de /responder (accion_id + metodo + descripcion), nunca como fotografía', () => {
  assert.deepEqual(buildAnswer('act-001', 'descripcion', { descripcion: ' Cajas de libros ' }), { accion_id: 'act-001', metodo: 'descripcion', descripcion: 'Cajas de libros' })
  assert.throws(() => buildAnswer('act-001', 'fotografia', {}), /\/analizar/)
  assert.throws(() => buildAnswer('act-001', 'descripcion', { descripcion: '  ' }))
})

test('peso manual exige un peso > 0 y es por unidad; desconocido no lleva datos', () => {
  assert.deepEqual(buildAnswer('act-002', 'peso_manual', { pesoUnitarioKg: 35 }), { accion_id: 'act-002', metodo: 'peso_manual', peso_unitario_kg: 35 })
  assert.throws(() => buildAnswer('act-002', 'peso_manual', { pesoUnitarioKg: 0 }))
  assert.deepEqual(buildAnswer('act-002', 'desconocido', { descripcion: 'ignorada' }), { accion_id: 'act-002', metodo: 'desconocido' })
})

// --- 7.3 Fotografías, grupos y límites -------------------------------------------------------------------------------------------------

test('el grupo_id es estable por área aunque se renombre; dos fotos de un área comparten grupo', () => {
  const area: EvidenceArea = { id: 'area-7f3a', name: 'Sala', photos: [] }
  const before = groupIdForArea(area)
  area.name = 'Oficina'
  assert.equal(groupIdForArea(area), before)
  assert.equal(before, 'area-7f3a')
  assert.notEqual(groupIdForArea({ id: 'area-1' }), groupIdForArea({ id: 'area-2' }))
})

test('límite: máx. 2 fotos por área y 6 por cotización en el cliente', () => {
  const photo = (i: number) => ({ id: String(i), file: new File(['x'], `f${i}.jpg`, { type: 'image/jpeg' }), status: 'pending' as const })
  const a: EvidenceArea = { id: 'a', name: 'Sala', photos: [photo(1)] }
  const b: EvidenceArea = { id: 'b', name: 'Cocina', photos: [photo(2), photo(3)] }
  assert.equal(photoRoom([a, b], a), 1)
  assert.equal(photoRoom([a, b], b), 0)
  const c: EvidenceArea = { id: 'c', name: 'Baño', photos: [photo(4), photo(5)] }
  const d: EvidenceArea = { id: 'd', name: 'Otra', photos: [] }
  assert.equal(photoRoom([a, b, c, d], d), 1, 'ya hay 5; cabe 1 más en total')
  const e: EvidenceArea = { id: 'e', name: 'Otra', photos: [photo(6)] }
  assert.equal(photoRoom([a, b, c, e], e), 0, 'con 6 fotos no cabe ninguna más')
  assert.equal(photoRoom([a], a, 2, 2), 0, 'el backend ya registró 2 fotos del grupo (p. ej. una enviada como aclaración)')
  assert.equal(photoRoom([d], d, 0, 6), 0, 'el backend ya registró 6 fotos en la cotización')
})

test('una tercera fotografía del mismo grupo se bloquea con los intentos del backend; las respuestas por texto no consumen fotos', () => {
  const s = session()
  assert.equal(canSendPhoto(s, 'area-1'), true)
  const raw = structuredClone(fixture); raw.grupos[0].intentos_usuario = 2; raw.grupos[0].intentos_restantes = 0
  assert.equal(canSendPhoto(parseSession(raw), 'area-1'), false)
  const total = structuredClone(fixture); total.grupos = [1, 2, 3].map((n) => ({ ...total.grupos[0], grupo_id: `g${n}`, intentos_usuario: 2, intentos_restantes: 0 }))
  assert.equal(canSendPhoto(parseSession(total), 'otro'), false, '6 fotos usadas en total')
  assert.deepEqual(buildAnswer('act-001', 'descripcion', { descripcion: 'libros' }), { accion_id: 'act-001', metodo: 'descripcion', descripcion: 'libros' }, 'el cuerpo de /responder no contiene ningún archivo')
})

test('formatos: JPEG, PNG y WebP; HEIC recibe una instrucción comprensible', () => {
  assert.equal(photoFormatProblem({ name: 'a.jpg', type: 'image/jpeg' }), null)
  assert.equal(photoFormatProblem({ name: 'a.png', type: 'image/png' }), null)
  assert.equal(photoFormatProblem({ name: 'a.webp', type: 'image/webp' }), null)
  assert.equal(photoFormatProblem({ name: 'IMG_1.JPG', type: '' }), null, 'algunos Android no informan el tipo')
  assert.match(photoFormatProblem({ name: 'IMG_1.HEIC', type: 'image/heic' }) ?? '', /HEIC.*JPEG/)
  assert.match(photoFormatProblem({ name: 'a.gif', type: 'image/gif' }) ?? '', /JPEG, PNG o WebP/)
})

// --- 7.6 Idempotencia ---------------------------------------------------------------------------------------------------------------------

test('misma operación repetida → misma clave; otra versión, otro inventario o tras éxito → clave nueva', () => {
  let n = 0
  const ring = createKeyring(() => `clave-${++n}-xxxxxxxx`)
  const k1 = ring.keyFor('confirm', 'v4:inv-A')
  assert.equal(ring.keyFor('confirm', 'v4:inv-A'), k1, 'reintento idéntico (resultado desconocido) conserva la clave')
  assert.notEqual(ring.keyFor('confirm', 'v5:inv-A'), k1, 'tras PUT /traslado sube la versión → clave nueva')
  const k3 = ring.keyFor('confirm', 'v5:inv-B')
  assert.notEqual(k3, k1)
  ring.release('confirm')
  assert.notEqual(ring.keyFor('confirm', 'v5:inv-B'), k3, 'tras terminar la operación la clave no se reutiliza')
  assert.notEqual(ring.keyFor('analyze:foto-2', 'g:f2.jpg'), ring.keyFor('analyze:foto-1', 'g:f1.jpg'), 'cada foto tiene su propia clave')
})

test('las claves generadas cumplen el formato del backend (8–100 caracteres seguros)', () => {
  const key = createKeyring(() => '0b6c7f3e-1a2b-4c3d-8e9f-001122334455').keyFor('x', 'y')
  assert.match(key, /^[A-Za-z0-9._:-]{8,100}$/)
})

// --- 7.2 Traslado --------------------------------------------------------------------------------------------------------------------------

test('traslado: distancia vacía = null (no se inventa); el valor y los pisos se respetan; se rechazan valores inválidos', () => {
  const base = { ...emptyTrasladoForm, origin: 'San José', destination: 'Heredia' }
  const sinDistancia = formToTraslado(base)
  assert.ok(sinDistancia.ok && sinDistancia.value.distancia_km === null)
  const con = formToTraslado({ ...base, distance: '12', floorO: '2', floorD: '0', liftO: true, access: 'restringido' })
  assert.ok(con.ok)
  if (con.ok) assert.deepEqual(con.value, { origen: 'San José', destino: 'Heredia', distancia_km: 12, piso_origen: 2, piso_destino: 0, elevador_origen: true, elevador_destino: false, acceso: 'restringido' })
  const coma = formToTraslado({ ...base, distance: '12,5' }); assert.ok(coma.ok && coma.value.distancia_km === 12.5)
  assert.equal(formToTraslado({ ...base, distance: 'abc' }).ok, false)
  assert.equal(formToTraslado({ ...base, distance: '-3' }).ok, false)
  assert.equal(formToTraslado({ ...base, floorO: '1.5' }).ok, false)
  assert.equal(formToTraslado({ ...base, origin: '' }).ok, false)
})

test('traslado: se detecta si cambió respecto del guardado en el backend', () => {
  const s = session()
  const same = formToTraslado({ ...emptyTrasladoForm, origin: 'A', destination: 'B' })
  assert.ok(same.ok && sameTraslado(same.value, s.traslado))
  const changed = formToTraslado({ ...emptyTrasladoForm, origin: 'A', destination: 'B', distance: '12' })
  assert.ok(changed.ok && !sameTraslado(changed.value, s.traslado))
})

// --- 7.9 URLs ---------------------------------------------------------------------------------------------------------------------------

test('URLs de PDF y seguimiento: sin duplicar /api, sin localhost en un teléfono, sin inventar enlaces', () => {
  const api = 'https://back.example.trycloudflare.com/api'
  const page = 'https://front.example.trycloudflare.com'
  assert.equal(resolveBackendUrl('/api/cotizaciones/COT-1/pdf', api, page), 'https://back.example.trycloudflare.com/api/cotizaciones/COT-1/pdf')
  assert.equal(resolveBackendUrl('/api/seguimiento/tok', api, page), 'https://back.example.trycloudflare.com/api/seguimiento/tok')
  assert.equal(resolveBackendUrl('/cotizaciones/COT-1/pdf', api, page), 'https://back.example.trycloudflare.com/api/cotizaciones/COT-1/pdf')
  assert.equal(resolveBackendUrl('http://localhost:8000/api/seguimiento/tok', api, page), 'https://back.example.trycloudflare.com/api/seguimiento/tok', 'localhost del servidor se reemplaza por el origen público del backend')
  assert.equal(resolveBackendUrl('https://otro.example.com/api/seguimiento/tok', api, page), 'https://otro.example.com/api/seguimiento/tok')
  assert.equal(resolveBackendUrl('/api/cotizaciones/COT-1/pdf', 'http://localhost:8000/api', 'http://localhost:5173'), 'http://localhost:8000/api/cotizaciones/COT-1/pdf')
  assert.equal(resolveBackendUrl('/api/cotizaciones/COT-1/pdf', '/api', 'https://app.example.com'), 'https://app.example.com/api/cotizaciones/COT-1/pdf', 'base relativa: mismo origen')
  assert.equal(resolveBackendUrl(null, api, page), null)
  assert.equal(resolveBackendUrl('', api, page), null)
})

// --- 7.10 Identificación del proveedor ---------------------------------------------------------------------------------------------------

test('simulado: se toma del cuerpo, se conserva entre llamadas y un resultado sin el campo no lo borra ni lo inventa', () => {
  assert.equal(mergeSimulated(null, { simulado: true }), true)
  assert.equal(mergeSimulated(true, { cotizacion_id: 'x' }), true, 'tras aclaraciones sin el campo sigue marcado')
  assert.equal(mergeSimulated(null, { cotizacion_id: 'x' }), null, 'sin información no se infiere que sea real')
  assert.equal(mergeSimulated(null, { simulado: false }), false)
  assert.equal(mergeSimulated(false, { simulado: true }), true)
  assert.equal(mergeSimulated(true, { simulado: false }), true, 'una sola foto simulada basta para avisar')
})

// --- 7.11 Mensajes de error ------------------------------------------------------------------------------------------------------------

test('error.codigo → mensaje comprensible, sin variables, llaves, tokens ni "Activity"', () => {
  const codes = ['modo_real_deshabilitado', 'credenciales_ausentes', 'modelo_no_autorizado', 'configuracion_invalida', 'registro_no_confiable', 'proveedor_autenticacion', 'proveedor_cuota', 'proveedor_servidor',
    'proveedor_conexion', 'proveedor_solicitud_invalida', 'proveedor_timeout', 'proveedor_respuesta_invalida', 'reintentos_agotados', 'limite_de_fotos', 'limite_fotos_cotizacion', 'limite_llamadas_cotizacion',
    'estado_incompatible', 'confirmacion_degrada_datos', 'identificadores_invalidos', 'imagen_formato_no_admitido', 'imagen_demasiado_grande', 'solicitud_en_curso', 'ocupado']
  const technical = 'Falta OPENROUTER_API_KEY; revisa AI_LAB_REAL_ENABLED, PANEL_TOKEN y OpenRouter Activity del laboratorio'
  for (const code of codes) {
    const message = friendlyError(code, 503, technical)
    assert.doesNotMatch(message, /OPENROUTER|API_KEY|PANEL_TOKEN|AI_[A-Z]|Activity|laboratorio|VITE_/i, code)
    assert.ok(message.length > 20, code)
  }
  assert.doesNotMatch(friendlyError('codigo_desconocido', 400, technical), /OPENROUTER|API_KEY|PANEL_TOKEN|AI_[A-Z]|Activity|laboratorio/i)
  assert.equal(friendlyError('codigo_desconocido', 422, 'La distancia no es válida'), 'La distancia no es válida', 'un mensaje de dominio sin datos sensibles se conserva')
  assert.match(friendlyError('proveedor_timeout', 504), /no se reenvía automáticamente/)
  assert.match(friendlyError('limite_de_fotos', 409), /máximo de 2 fotograf/)
})

// --- 7.4 Contrato de lectura ----------------------------------------------------------------------------------------------------------

test('parseSession conserva el estado, el motivo, la versión, los grupos y el traslado del backend', () => {
  const s = session()
  assert.equal(s.estado, 'awaiting_information')
  assert.equal(s.version, fixture.version)
  assert.equal(s.confirmada, false)
  assert.equal(s.traslado.distancia_km, null)
  assert.equal(s.grupos[0].intentosRestantes, 1)
  assert.equal(s.objetos.length, 4)
})

test('INT-004.B: peso y medidas faltantes solo se completan con datos escritos por la persona (origen usuario); nada se inventa', () => {
  const s = session(); const d = draftFromSession(s)
  const mesa = d.lines.find((l) => /mesa/i.test(l.obj.nombre))!
  assert.deepEqual(missingData(mesa.obj), ['peso', 'medidas'])
  assert.deepEqual(missingData(d.lines.find((l) => /sof/i.test(l.obj.nombre))!.obj), [])
  assert.equal(userDataProblem({ pesoKg: '', largo: '100', ancho: '', alto: '' }) !== null, true, 'medidas incompletas')
  assert.equal(userDataProblem({ pesoKg: '-3', largo: '', ancho: '', alto: '' }) !== null, true)
  assert.equal(userDataProblem({ pesoKg: '', largo: '', ancho: '', alto: '' }), null)
  const same = setUserData(d, mesa.key, { pesoKg: '', largo: '', ancho: '', alto: '' })
  assert.equal(same.lines.find((l) => l.key === mesa.key)!.obj.peso_unitario_kg, null, 'vacío no inventa un peso')
  const onlyWeight = setUserData(d, mesa.key, { pesoKg: '35', largo: '', ancho: '', alto: '' }).lines.find((l) => l.key === mesa.key)!.obj
  assert.deepEqual(onlyWeight.peso_unitario_kg, { min: null, estimado: 35, max: null }); assert.equal(onlyWeight.origen_peso, 'usuario'); assert.deepEqual(missingData(onlyWeight), ['medidas'])
  const all = setUserData(d, mesa.key, { pesoKg: '35,5', largo: '160', ancho: '90', alto: '75' }).lines.find((l) => l.key === mesa.key)!.obj
  assert.deepEqual(all.medidas_cm, [160, 90, 75]); assert.equal(all.origen_medidas, 'usuario'); assert.equal(all.peso_unitario_kg!.estimado, 35.5)
  assert.equal(all.catalogo_id, null, 'no se asigna ninguna variante del catálogo')
})

test('INT-004.C: texto libre → valores sugeridos solo si son inequívocos (sin IA, sin asumir unidades)', async () => {
  const { parseMeasureText } = await import('../src/agentModel.ts')
  const dims = { largo: '180', ancho: '90', alto: '76' }
  assert.deepEqual(parseMeasureText('180 x 90 x 76 cm'), dims)
  assert.deepEqual(parseMeasureText('180 × 90 × 76 centímetros'), dims)
  assert.deepEqual(parseMeasureText('1.80 metros de largo, 90 cm de ancho y 76 cm de alto'), dims)
  assert.deepEqual(parseMeasureText('Pesa 45 kg y mide 180 x 90 x 76 cm'), { pesoKg: '45', ...dims })
  assert.deepEqual(parseMeasureText('1,8 x 0,9 x 0,76 m'), dims)
  assert.deepEqual(parseMeasureText('pesa 45,5 kg'), { pesoKg: '45,5' })
  for (const ambiguous of ['de 6 personas', '180 x 90 x 76', '180 x 90 cm', '1,8 m x 90 cm x 76 cm', 'mide 180 de largo y 90 de ancho', '90 cm de ancho y 76 cm de alto', '2 metros de largo, 1 m de largo, 90 cm de ancho y 76 cm de alto', '180 x 90 x 76 cm o 200 x 100 x 80 cm', 'pesa 45 kg o 50 kg', 'Cajas de libros', '']) {
    assert.equal(parseMeasureText(ambiguous), null, `no debe interpretar: «${ambiguous}»`)
  }
  assert.equal(parseMeasureText('de 6 personas'), null, 'una variante no son medidas: la resuelve el backend')
})
