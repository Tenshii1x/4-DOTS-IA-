// INT-004 — recorrido HTTP real (NO es una prueba de navegador): ejecuta el mismo `src/api.ts` y `src/agentModel.ts` que usa la aplicación contra un backend en modo Mock.
// Se omite si no defines INT004_API (p. ej. http://127.0.0.1:58004/api). Úsalo SOLO contra un backend de pruebas con Mock y una base desechable; no contra tu base de trabajo.
//   INT004_API=http://127.0.0.1:58004/api npm test
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  actionQueue, quantityNotes, blockingActions, buildAnswer, buildConfirmPayload, canSendPhoto, createKeyring, draftFromSession, emptyTrasladoForm, formToTraslado, groupIdForArea, mergeSimulated, pendingBoxCount, removeLine,
  type Json, type Traslado,
} from '../src/agentModel.ts'

const API = process.env.INT004_API
const skip = API ? false : 'define INT004_API para ejecutar el recorrido HTTP (backend Mock desechable)'
const FOTOS = [1, 2, 3, 4].map((n) => readFileSync(new URL(`./fixtures/foto_demo_${n}.jpg`, import.meta.url)))   // imágenes distintas: el backend rechaza la misma imagen dos veces en un grupo
const photo = (name: string, n: number) => new File([FOTOS[n - 1]], name, { type: 'image/jpeg', lastModified: 1 })

test('INT-004 recorrido HTTP completo con Mock (escenarios A, B, C, D, E, F, G, H, I)', { skip }, async (t) => {
  Object.assign(globalThis, { window: { location: { origin: 'http://localhost:5173' } }, sessionStorage: { getItem: () => null, setItem: () => undefined } })
  const { api, ApiError, setApiBaseUrl, newKey } = await import('../src/api.ts')
  setApiBaseUrl(API as string)
  const keys = createKeyring(newKey)
  const form = (distance: string) => { const r = formToTraslado({ ...emptyTrasladoForm, origin: 'Origen de prueba', destination: 'Destino de prueba', distance }); assert.ok(r.ok); return (r as { ok: true; value: Traslado }).value }

  const created = await api.createRequest({ serviceType: 'mudanza', traslado: form('') })   // sin distancia a propósito (escenario F)
  const id = created.id
  assert.match(id, /^COT-/)
  let simulated: boolean | null = null
  const area = { id: 'area-1', name: 'Sala', photos: [] }

  await t.test('B/C: dos fotos de una misma área comparten grupo_id y el inventario consolidado no duplica objetos', async () => {
    for (const [n, name] of [[1, 'sala-1.jpg'], [2, 'sala-2.jpg']] as const) {
      const f = photo(name, n)
      const body = await api.analyzePhoto(id, f, groupIdForArea(area), keys.keyFor(`analyze:${name}`, `${f.name}:${f.size}`))
      keys.release(`analyze:${name}`); simulated = mergeSimulated(simulated, body)
      assert.equal(body.grupo_id, 'area-1')
    }
    const s = await api.getSession(id)
    assert.equal(s.grupos.length, 1, 'un solo grupo para el área')
    assert.equal(s.grupos[0].intentosUsuario, 2)
    assert.equal(new Set(s.objetos.map((o) => o.id)).size, s.objetos.length)
    assert.equal(s.objetos.length, 4, 'sofá, mesa, TV y cajas: sin duplicados al sumar la segunda foto')
    assert.equal(pendingBoxCount(s), 5, '5 cajas, no 1')
  })

  await t.test('H: Mock se identifica como simulado desde el cuerpo de la respuesta', () => { assert.equal(simulated, true) })

  await t.test('D: una tercera foto del mismo grupo se bloquea (cliente y backend) con mensaje comprensible', async () => {
    const s = await api.getSession(id)
    assert.equal(canSendPhoto(s, 'area-1'), false)
    const f = photo('sala-3.jpg', 3)
    await assert.rejects(api.analyzePhoto(id, f, 'area-1', newKey()), (e: any) => {
      assert.ok(e instanceof ApiError); assert.equal(e.codigo, 'limite_de_fotos'); assert.equal(e.status, 409)
      assert.doesNotMatch(e.message, /OPENROUTER|API_KEY|AI_[A-Z]/); return true
    })
  })

  await t.test('la misma imagen enviada otra vez al grupo se rechaza con un mensaje comprensible y no cuenta como foto nueva', async () => {
    const other = (await api.createRequest({ serviceType: 'mudanza', traslado: form('12') })).id
    await api.analyzePhoto(other, photo('a.jpg', 1), 'area-1', newKey())
    await assert.rejects(api.analyzePhoto(other, photo('b.jpg', 1), 'area-1', newKey()), (e: any) => { assert.equal(e.codigo, 'foto_ya_analizada'); assert.match(e.message, /otra foto distinta/); return true })
    assert.equal((await api.getSession(other)).grupos[0].intentosUsuario, 1)
  })

  await t.test('B/D: «Cajas de libros» se tramita por /responder, sin consumir fotos, y actualiza el inventario', async () => {
    let s = await api.getSession(id)
    const before = s.grupos[0].intentosUsuario
    const action = blockingActions(s)[0]
    assert.equal(action.tipo, 'confirmar_contenido'); assert.ok(action.metodos.includes('descripcion'))
    const answer = buildAnswer(action.id, 'descripcion', { descripcion: 'Cajas de libros' })
    s = await api.respond(id, answer, keys.keyFor('respond', `${s.version}:${JSON.stringify(answer)}`)); keys.release('respond')
    assert.equal(s.grupos[0].intentosUsuario, before, 'la respuesta por texto no consume fotografías')
    assert.equal(blockingActions(s).length, 0, 'ya no queda la acción resuelta')
    assert.ok(quantityNotes(s).length === 1, 'la 2.ª foto genera un aviso de cantidad que se resuelve al confirmar (no con texto libre)')
    const cajas = s.objetos.filter((o) => o.categoria === 'cajas')
    assert.equal(cajas.reduce((n, o) => n + o.cantidad, 0), 5, 'se conservan las 5 cajas')
    assert.ok(cajas.every((o) => o.contenido && /libro/i.test(o.contenido)), 'contenido reconocido')
    assert.ok(cajas.every((o) => o.peso_unitario_kg !== null), 'peso de catálogo de la caja de libros')
  })

  await t.test('E: omitir un objeto SIN listarlo sigue siendo 422 (protecciones COR-015 intactas)', async () => {
    const s = await api.getSession(id)
    const d = draftFromSession(s)
    const sinTv = { ...buildConfirmPayload(d), inventario: buildConfirmPayload(d).inventario.slice(1) }
    await assert.rejects(api.confirm(id, sinTv, newKey()), (e: any) => { assert.equal(e.codigo, 'confirmacion_degrada_datos'); return true })
    const sinCategoria = buildConfirmPayload(d); sinCategoria.inventario[0].categoria = null
    await assert.rejects(api.confirm(id, sinCategoria, newKey()), (e: any) => { assert.equal(e.codigo, 'confirmacion_degrada_datos'); return true })
  })

  let firstVersion = 0
  await t.test('F: sin distancia, /confirmar deja manual_review con el motivo (no es un error técnico) y sin precio', async () => {
    const s = await api.getSession(id); firstVersion = s.version
    const payload = buildConfirmPayload(draftFromSession(s))
    const key = keys.keyFor('confirm', `${s.version}:${JSON.stringify(payload)}`)
    const after = await api.confirm(id, payload, key); keys.release('confirm')
    assert.equal(after.estado, 'manual_review'); assert.match(after.motivo ?? '', /distancia/i)
    await assert.rejects(api.getQuote(id), (e: any) => { assert.ok(e instanceof ApiError); assert.equal(e.status, undefined, 'no es un error HTTP'); return true })
    const raw = await (await fetch(`${API}/cotizaciones/${id}`)).json()
    assert.equal(raw.precio, null, 'escenario G: sin precio inventado'); assert.equal(raw.vehiculo, null); assert.equal(raw.pdf_url, null)
  })

  await t.test('F/G: corregir el traslado invalida la confirmación; una pregunta pendiente que falta sigue dejando manual_review CON motivo y sin precio', async () => {
    const edited = await api.updateTraslado(id, form('12'))
    assert.equal(edited.traslado.distancia_km, 12); assert.equal(edited.confirmada, false); assert.ok(edited.version > firstVersion)
    const payload = buildConfirmPayload(draftFromSession(edited))
    const oldKey = keys.keyFor('confirm', `${firstVersion}:${JSON.stringify(payload)}`)
    const newOne = keys.keyFor('confirm', `${edited.version}:${JSON.stringify(payload)}`)
    assert.notEqual(oldKey, newOne, 'otra versión → otra Idempotency-Key')
    const after = await api.confirm(id, payload, newOne); keys.release('confirm')
    assert.equal(after.estado, 'manual_review', 'la mesa sigue sin peso ni medidas: no se inventa un precio')
    assert.match(after.motivo ?? '', /Mesa de comedor/)
    assert.ok(actionQueue(after).length > 0, 'la pregunta de la mesa sigue disponible para responderse desde la pantalla de revisión')
    await assert.rejects(api.getQuote(id))
  })

  await t.test('F: responder la pregunta pendiente y reconfirmar con una clave NUEVA completa la cotización', async () => {
    let s = await api.getSession(id)
    for (const action of actionQueue(s)) {
      const answer = buildAnswer(action.id, 'descripcion', { descripcion: 'de 6 personas' })
      s = await api.respond(id, answer, keys.keyFor('respond', `${s.version}:${JSON.stringify(answer)}`)); keys.release('respond')
    }
    assert.equal(actionQueue(s).length, 0)
    assert.ok(s.objetos.some((o) => /6 personas/i.test(o.nombre)), 'el nombre canónico de la variante lo devuelve el backend')
    const payload = buildConfirmPayload(draftFromSession(s))
    const after = await api.confirm(id, payload, keys.keyFor('confirm', `${s.version}:${JSON.stringify(payload)}`)); keys.release('confirm')
    assert.equal(after.estado, 'completed')
  })

  await t.test('A/I: resultado real: precio, vehículo, ayudantes, caso, PDF y seguimiento resueltos contra el backend', async () => {
    const quote = await api.getQuote(id)
    const raw = await (await fetch(`${API}/cotizaciones/${id}`)).json()
    assert.equal(quote.minPrice, raw.precio.min); assert.equal(quote.maxPrice, raw.precio.max); assert.equal(quote.currency, raw.precio.moneda)
    assert.equal(quote.vehicle, raw.vehiculo.nombre); assert.equal(quote.helpers, raw.ayudantes)
    assert.equal(quote.weightKg, raw.peso_estimado_kg); assert.equal(quote.volumeM3, raw.volumen_m3)
    assert.ok(quote.casoId && quote.casoId === raw.caso_id)
    assert.ok(quote.minPrice > 0 && quote.maxPrice >= quote.minPrice)
    const origin = new URL(API as string).origin
    assert.equal(quote.pdfUrl, `${origin}/api/cotizaciones/${id}/pdf`, 'sin /api duplicado')
    assert.ok(quote.trackingUrl?.startsWith(`${origin}/api/seguimiento/`))
    const pdf = await fetch(quote.pdfUrl as string); assert.equal(pdf.status, 200); assert.match(pdf.headers.get('content-type') ?? '', /application\/pdf/)
    assert.equal(Buffer.from(await pdf.arrayBuffer()).subarray(0, 4).toString(), '%PDF')
    const seg = await fetch(quote.trackingUrl as string); assert.equal(seg.status, 200); assert.ok((await seg.json()).caso_id ?? true)
    console.log(`    precio ${quote.minPrice}–${quote.maxPrice} ${quote.currency} · ${quote.vehicle} · ayudantes ${quote.helpers} · caso ${quote.casoId}`)
  })

  await t.test('E: eliminar un objeto a propósito con ids_eliminados es aceptado', async () => {
    const other = (await api.createRequest({ serviceType: 'mudanza', traslado: form('12') })).id
    const f = photo('otra.jpg', 4)
    await api.analyzePhoto(other, f, 'area-1', newKey())
    let s = await api.getSession(other)
    for (const a of blockingActions(s)) { const body = buildAnswer(a.id, 'desconocido', {}); s = await api.respond(other, body, newKey()) }
    for (const a of actionQueue(s)) { s = await api.respond(other, buildAnswer(a.id, 'desconocido', {}), newKey()) }
    const tv = s.objetos.find((o) => /televisor/i.test(o.nombre)) as { id: string | null }
    const d = removeLine(draftFromSession(s), tv.id as string)
    const payload = buildConfirmPayload(d)
    assert.deepEqual(payload.ids_eliminados, [tv.id])
    const after = await api.confirm(other, payload, newKey())
    assert.ok(!after.objetos.some((o) => o.id === tv.id), 'el televisor eliminado ya no está')
    assert.notEqual(after.estado, 'failed')
  })

  await t.test('misma Idempotency-Key + misma operación = respuesta repetida sin duplicar (reintento de red seguro)', async () => {
    const s = await api.getSession(id)
    const payload: Json = buildConfirmPayload(draftFromSession(s))
    const key = newKey()
    const a = await api.confirm(id, payload, key).catch((e) => e)
    const b = await api.confirm(id, payload, key).catch((e) => e)
    assert.equal(a instanceof Error, b instanceof Error)
    if (!(a instanceof Error) && !(b instanceof Error)) assert.equal(a.estado, b.estado)
  })
})
