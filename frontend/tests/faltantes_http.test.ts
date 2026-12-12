// INT-004.B — regresión: un objeto sin peso ni medidas que ya no tiene pregunta pendiente (p. ej. «Mesa de comedor» respondida como «desconocido»)
// debe poder completarse con datos del usuario al reconfirmar; sin ellos queda en manual_review sin precio. Se omite sin INT004_API (backend Mock desechable).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { actionQueue, blockingActions, buildAnswer, buildConfirmPayload, draftFromSession, emptyTrasladoForm, formToTraslado, missingData, setUserData } from '../src/agentModel.ts'

const API = process.env.INT004_API
const skip = API ? false : 'define INT004_API para ejecutar el recorrido HTTP (backend Mock desechable)'

test('INT-004.B mesa respondida «desconocido» → manual_review sin preguntas → completar peso y medidas → completed', { skip }, async (t) => {
  Object.assign(globalThis, { window: { location: { origin: 'http://localhost:5173' } }, sessionStorage: { getItem: () => null, setItem: () => undefined } })
  const { api, newKey, setApiBaseUrl } = await import('../src/api.ts')
  setApiBaseUrl(API as string)
  const r = formToTraslado({ ...emptyTrasladoForm, origin: 'O', destination: 'D', distance: '12' }); assert.ok(r.ok)
  const id = (await api.createRequest({ serviceType: 'mudanza', traslado: (r as { ok: true; value: any }).value })).id
  await api.analyzePhoto(id, new File([readFileSync(new URL('./fixtures/foto_demo_1.jpg', import.meta.url))], 'a.jpg', { type: 'image/jpeg', lastModified: 1 }), 'area-1', newKey())
  let s = await api.getSession(id)
  for (const a of blockingActions(s)) s = await api.respond(id, buildAnswer(a.id, 'descripcion', { descripcion: 'Cajas de libros' }), newKey())
  for (const a of actionQueue(s)) s = await api.respond(id, buildAnswer(a.id, 'desconocido', {}), newKey())
  assert.equal(actionQueue(s).length, 0)

  await t.test('sin datos del usuario: manual_review con motivo, sin acciones y sin precio (no se inventa nada)', async () => {
    const after = await api.confirm(id, buildConfirmPayload(draftFromSession(s)), newKey())
    assert.equal(after.estado, 'manual_review'); assert.match(after.motivo ?? '', /Mesa de comedor/)
    assert.equal(actionQueue(after).length, 0, 'el backend ya no ofrece pregunta: la única vía es editar peso y medidas al reconfirmar')
    const mesa = after.objetos.find((o) => /mesa/i.test(o.nombre))!
    assert.deepEqual(missingData(mesa), ['peso', 'medidas'])
    assert.equal((await (await fetch(`${API}/cotizaciones/${id}`)).json()).precio, null)
    s = after
  })

  await t.test('COR-015 sigue activo: un valor editado sin origen «usuario» se rechaza', async () => {
    const d = draftFromSession(s); const mesa = d.lines.find((l) => /mesa/i.test(l.obj.nombre))!
    const bad = buildConfirmPayload({ ...d, lines: d.lines.map((l) => l === mesa ? { ...l, obj: { ...l.obj, peso_unitario_kg: { min: null, estimado: 30, max: null } } } : l) })
    await assert.rejects(api.confirm(id, bad, newKey()))
  })

  await t.test('con peso y medidas escritos por la persona (origen usuario) la reconfirmación calcula el precio', async () => {
    const d0 = draftFromSession(s); const mesa = d0.lines.find((l) => /mesa/i.test(l.obj.nombre))!
    const d = setUserData(d0, mesa.key, { pesoKg: '35', largo: '160', ancho: '90', alto: '75' })
    const m = d.lines.find((l) => l.key === mesa.key)!.obj
    assert.equal(m.origen_peso, 'usuario'); assert.equal(m.origen_medidas, 'usuario')
    const after = await api.confirm(id, buildConfirmPayload(d), newKey())
    assert.equal(after.estado, 'completed')
    const q = await api.getQuote(id); assert.ok(q.minPrice > 0)
  })
})

test('INT-004.C: dimensiones en texto libre no las incorpora el backend (solo identifica variantes); el texto se interpreta aquí y se confirma por formulario', { skip }, async () => {
  Object.assign(globalThis, { window: { location: { origin: 'http://localhost:5173' } }, sessionStorage: { getItem: () => null, setItem: () => undefined } })
  const { api, newKey, setApiBaseUrl } = await import('../src/api.ts')
  const { parseMeasureText } = await import('../src/agentModel.ts')
  setApiBaseUrl(API as string)
  const r = formToTraslado({ ...emptyTrasladoForm, origin: 'O', destination: 'D', distance: '12' }); assert.ok(r.ok)
  const id = (await api.createRequest({ serviceType: 'mudanza', traslado: (r as { ok: true; value: any }).value })).id
  await api.analyzePhoto(id, new File([readFileSync(new URL('./fixtures/foto_demo_2.jpg', import.meta.url))], 'b.jpg', { type: 'image/jpeg', lastModified: 1 }), 'area-1', newKey())
  let s = await api.getSession(id)
  for (const a of blockingActions(s)) s = await api.respond(id, buildAnswer(a.id, 'descripcion', { descripcion: 'Cajas de libros' }), newKey())
  const text = 'Pesa 45 kg y mide 180 x 90 x 76 cm'
  const question = actionQueue(s).find((a) => a.objetoId)!
  s = await api.respond(id, buildAnswer(question.id, 'descripcion', { descripcion: text }), newKey())
  const mesa = s.objetos.find((o) => o.id === question.objetoId)!
  assert.deepEqual(missingData(mesa), ['peso', 'medidas'], 'limitación del contrato/agente: el texto con medidas no llena el inventario')
  assert.equal(mesa.catalogo_id, null)
  const hint = parseMeasureText(text)!
  const d0 = draftFromSession(s)
  const d = setUserData(d0, d0.lines.find((l) => l.obj.id === mesa.id)!.key, { pesoKg: '', largo: '', ancho: '', alto: '', ...hint })
  const after = await api.confirm(id, buildConfirmPayload(d), newKey())
  assert.equal(after.estado, 'completed')
  const m = after.objetos.find((o) => o.id === mesa.id)!
  assert.deepEqual(m.medidas_cm, [180, 90, 76]); assert.equal(m.origen_medidas, 'usuario'); assert.equal(m.peso_unitario_kg?.estimado, 45); assert.equal(m.origen_peso, 'usuario')
})
