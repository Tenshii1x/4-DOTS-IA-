/**
 * INT-004 — Modelo autoritativo del agente (lógica pura, sin React ni `import.meta`).
 *
 * El backend es la fuente de verdad: este módulo solo (1) conserva intacto lo que devuelve `GET /estado`, `/responder` y `/confirmar`,
 * (2) construye el payload de confirmación a partir de ese inventario (COR-015: nunca vacía categoría, contenido, medidas, pesos ni procedencias),
 * (3) deriva lo que se muestra (cajas, preguntas, estados) y (4) gestiona claves de idempotencia, URLs y mensajes de error.
 * No calcula precios ni interpreta texto de la persona.
 */

export type Json = Record<string, any>
export type Origen = 'catalogo' | 'estimacion_ia' | 'usuario' | 'desconocido'
export type PesoRango = { min: number | null; estimado: number; max: number | null }

/** Objeto del inventario tal como lo define el contrato (CT-002). Se conserva completo. */
export type ServerObject = {
  id: string | null; grupo_id: string | null; catalogo_id: string | null; nombre: string; categoria: string | null; cantidad: number
  medidas_cm: [number, number, number] | null; origen_medidas: Origen; contenido: string | null
  peso_unitario_kg: PesoRango | null; origen_peso: Origen; requiere_revision: boolean
}
export type ActionType = 'otra_fotografia' | 'confirmar_contenido' | 'confirmar_peso' | 'confirmar_medidas' | 'confirmar_cantidad'
export type AnswerMethod = 'descripcion' | 'fotografia' | 'peso_manual' | 'desconocido'
export type PendingAction = { id: string; objetoId: string | null; grupoId: string; tipo: ActionType | string; pregunta: string; metodos: AnswerMethod[]; bloquea: boolean }
export type GroupState = { grupoId: string; intentosUsuario: number; intentosRestantes: number; estado: string | null; motivo: string | null }
export type Traslado = {
  origen: string; destino: string; distancia_km: number | null; piso_origen: number; piso_destino: number
  elevador_origen: boolean; elevador_destino: boolean; acceso: string
}
export type Session = {
  id: string; estado: string; motivo: string | null; traslado: Traslado; grupos: GroupState[]
  objetos: ServerObject[]; acciones: PendingAction[]; version: number; confirmada: boolean
}

export const MAX_FOTOS_GRUPO = 2
export const MAX_FOTOS_COTIZACION = 6
export const FORMATOS_FOTO = ['image/jpeg', 'image/png', 'image/webp']

const num = (v: unknown): number | null => typeof v === 'number' && Number.isFinite(v) ? v : null
const text = (v: unknown): string | null => typeof v === 'string' ? v : null

// --- Lectura del contrato ------------------------------------------------------------------------------------------------------

export function parseObject(raw: Json): ServerObject {
  const medidas = Array.isArray(raw.medidas_cm) && raw.medidas_cm.length === 3 ? raw.medidas_cm.map(Number) as [number, number, number] : null
  const peso = raw.peso_unitario_kg && num(raw.peso_unitario_kg.estimado) !== null
    ? { min: num(raw.peso_unitario_kg.min), estimado: raw.peso_unitario_kg.estimado as number, max: num(raw.peso_unitario_kg.max) } : null
  return {
    id: text(raw.id), grupo_id: text(raw.grupo_id), catalogo_id: text(raw.catalogo_id), nombre: text(raw.nombre) ?? 'Artículo', categoria: text(raw.categoria),
    cantidad: Math.max(1, Math.round(num(raw.cantidad) ?? 1)), medidas_cm: medidas, origen_medidas: (text(raw.origen_medidas) ?? 'desconocido') as Origen,
    contenido: text(raw.contenido), peso_unitario_kg: peso, origen_peso: (text(raw.origen_peso) ?? 'desconocido') as Origen, requiere_revision: Boolean(raw.requiere_revision),
  }
}

export function parseAction(raw: Json): PendingAction {
  return {
    id: String(raw.id), objetoId: text(raw.objeto_id), grupoId: String(raw.grupo_id ?? ''), tipo: String(raw.tipo ?? ''), pregunta: text(raw.pregunta) ?? '',
    metodos: (Array.isArray(raw.metodos_permitidos) ? raw.metodos_permitidos : []) as AnswerMethod[], bloquea: raw.bloquea_cotizacion !== false,
  }
}

export function parseTraslado(raw: Json = {}): Traslado {
  return {
    origen: text(raw.origen) ?? '', destino: text(raw.destino) ?? '', distancia_km: num(raw.distancia_km), piso_origen: num(raw.piso_origen) ?? 0, piso_destino: num(raw.piso_destino) ?? 0,
    elevador_origen: Boolean(raw.elevador_origen), elevador_destino: Boolean(raw.elevador_destino), acceso: text(raw.acceso) ?? 'normal',
  }
}

/** `EstadoCotizacion` (GET /estado, PUT /traslado, /responder, /confirmar). Las acciones llegan como `acciones_pendientes`. */
export function parseSession(raw: Json): Session {
  return {
    id: String(raw.cotizacion_id), estado: String(raw.estado ?? ''), motivo: text(raw.motivo), traslado: parseTraslado(raw.traslado),
    grupos: (Array.isArray(raw.grupos) ? raw.grupos : []).map((g: Json) => ({ grupoId: String(g.grupo_id), intentosUsuario: num(g.intentos_usuario) ?? 0, intentosRestantes: num(g.intentos_restantes) ?? 0, estado: text(g.estado), motivo: text(g.motivo) })),
    objetos: (Array.isArray(raw.inventario) ? raw.inventario : []).map(parseObject),
    acciones: (Array.isArray(raw.acciones_pendientes) ? raw.acciones_pendientes : []).map(parseAction),
    version: num(raw.version) ?? 0, confirmada: Boolean(raw.confirmada),
  }
}

/** `simulado` del cuerpo de /analizar (no depende de la cabecera X-Simulado, que CORS puede ocultar). `null` = no se sabe. */
export function mergeSimulated(previous: boolean | null, analysisBody: Json): boolean | null {
  const value = typeof analysisBody?.simulado === 'boolean' ? analysisBody.simulado : null
  if (value === null) return previous
  return previous === true || value === true ? true : false
}

// --- Acciones pendientes y cajas -----------------------------------------------------------------------------------------------------

export const blockingActions = (s: Session): PendingAction[] => s.acciones.filter((a) => a.bloquea)
/**
 * Cola de preguntas que se responden con /responder: primero las que bloquean la cotización; las demás (`bloquea_cotizacion=false`) se recomiendan y se pueden omitir.
 * `confirmar_cantidad` queda fuera: el backend la resuelve cuando la persona corrige las cantidades al confirmar el inventario (un texto libre no se puede interpretar con seguridad).
 */
export const actionQueue = (s: Session): PendingAction[] => { const open = s.acciones.filter((a) => a.tipo !== 'confirmar_cantidad'); return [...open.filter((a) => a.bloquea), ...open.filter((a) => !a.bloquea)] }
/** Avisos de cantidad (p. ej. «la segunda foto repite objetos»): se muestran con la pregunta del backend junto al inventario editable. */
export const quantityNotes = (s: Session): PendingAction[] => s.acciones.filter((a) => a.tipo === 'confirmar_cantidad')

/** Total de cajas por aclarar: suma de las cantidades de los objetos distintos con una acción `confirmar_contenido` (una línea de 5 cajas = 5). */
export function pendingBoxCount(s: Session): number {
  const ids = new Set(s.acciones.filter((a) => a.tipo === 'confirmar_contenido' && a.objetoId).map((a) => a.objetoId as string))
  return s.objetos.filter((o) => o.id !== null && ids.has(o.id)).reduce((sum, o) => sum + o.cantidad, 0)
}
export const boxesText = (n: number): string => `${n} ${n === 1 ? 'caja cerrada' : 'cajas cerradas'}`

export function actionTitle(tipo: string): string {
  return ({ otra_fotografia: 'Necesitamos otra fotografía', confirmar_contenido: 'Cuéntanos qué hay dentro', confirmar_peso: 'Confirma el peso', confirmar_medidas: 'Confirma las dimensiones', confirmar_cantidad: 'Confirma la cantidad' } as Record<string, string>)[tipo] ?? 'Necesitamos más información'
}
export function methodLabel(metodo: AnswerMethod): { title: string; description: string } {
  return ({
    descripcion: { title: 'Describir', description: 'Responde con una breve descripción' },
    fotografia: { title: 'Tomar otra foto', description: 'Envía una fotografía de esta área' },
    peso_manual: { title: 'Indicar peso', description: 'Agrega un estimado por unidad en kilogramos' },
    desconocido: { title: 'No lo sé', description: 'El negocio revisará este dato' },
  } as Record<AnswerMethod, { title: string; description: string }>)[metodo]
}
/** Una foto solo es una respuesta posible si el grupo conserva intentos y la cotización no llegó al tope. */
export function canSendPhoto(s: Session, grupoId: string): boolean {
  const g = s.grupos.find((x) => x.grupoId === grupoId)
  return photosUsed(s) < MAX_FOTOS_COTIZACION && (g ? g.intentosRestantes > 0 : true)
}
export const photosUsed = (s: Session): number => s.grupos.reduce((sum, g) => sum + g.intentosUsuario, 0)

/** Cuerpo de POST /responder según el método (el backend interpreta el texto; el frontend no). */
export function buildAnswer(accionId: string, metodo: AnswerMethod, data: { descripcion?: string; pesoUnitarioKg?: number }): Json {
  if (metodo === 'fotografia') throw new Error('Una fotografía se envía por /analizar, no por /responder.')
  if (metodo === 'descripcion') {
    const descripcion = (data.descripcion ?? '').trim()
    if (!descripcion) throw new Error('Escribe una descripción.')
    return { accion_id: accionId, metodo, descripcion }
  }
  if (metodo === 'peso_manual') {
    if (!data.pesoUnitarioKg || !(data.pesoUnitarioKg > 0)) throw new Error('Indica un peso mayor que cero.')
    return { accion_id: accionId, metodo, peso_unitario_kg: data.pesoUnitarioKg }
  }
  return { accion_id: accionId, metodo }
}

// --- Borrador de inventario y confirmación ------------------------------------------------------------------------------------------

export type DraftLine = { key: string; obj: ServerObject; isNew: boolean }
export type Draft = { lines: DraftLine[]; removedIds: string[] }

export const draftFromSession = (s: Session): Draft => ({ lines: s.objetos.map((obj) => ({ key: obj.id ?? `sin-id-${obj.nombre}`, obj, isNew: obj.id === null })), removedIds: [] })

export function changeQuantity(d: Draft, key: string, amount: number): Draft {
  return { ...d, lines: d.lines.map((l) => l.key === key ? { ...l, obj: { ...l.obj, cantidad: Math.min(500, Math.max(1, l.obj.cantidad + amount)) } } : l) }
}
/** Quitar una línea existente la registra en `ids_eliminados`; quitar una nueva simplemente la descarta. */
export function removeLine(d: Draft, key: string): Draft {
  const line = d.lines.find((l) => l.key === key)
  if (!line) return d
  return { lines: d.lines.filter((l) => l.key !== key), removedIds: !line.isNew && line.obj.id ? [...d.removedIds, line.obj.id] : d.removedIds }
}
export type CatalogItem = { id: string; nombre: string; categoria: string | null; contenido: string | null; medidas_cm: [number, number, number] | null; peso_unitario_kg: PesoRango | null }
export function parseCatalogItem(raw: Json): CatalogItem {
  const o = parseObject({ ...raw, catalogo_id: raw.id })
  return { id: String(raw.id), nombre: o.nombre, categoria: o.categoria, contenido: o.contenido, medidas_cm: o.medidas_cm, peso_unitario_kg: o.peso_unitario_kg }
}
/** Agrega un artículo del catálogo: si la línea ya existe con el mismo `catalogo_id` suma 1; si no, crea una línea nueva SIN id (lo asigna el servidor). */
export function addCatalogLine(d: Draft, item: CatalogItem, newKey: string): Draft {
  const existing = d.lines.find((l) => l.obj.catalogo_id === item.id)
  if (existing) return changeQuantity(d, existing.key, 1)
  const obj: ServerObject = {
    id: null, grupo_id: 'inventario', catalogo_id: item.id, nombre: item.nombre, categoria: item.categoria, cantidad: 1,
    medidas_cm: item.medidas_cm, origen_medidas: item.medidas_cm ? 'catalogo' : 'desconocido', contenido: item.contenido,
    peso_unitario_kg: item.peso_unitario_kg, origen_peso: item.peso_unitario_kg ? 'catalogo' : 'desconocido', requiere_revision: false,
  }
  return { ...d, lines: [...d.lines, { key: newKey, obj, isNew: true }] }
}

/** Datos que el backend exige para calcular y que el objeto aún no tiene (peso o medidas desconocidos). */
export function missingData(o: ServerObject): Array<'peso' | 'medidas'> {
  const out: Array<'peso' | 'medidas'> = []
  if (!o.peso_unitario_kg) out.push('peso')
  if (!o.medidas_cm) out.push('medidas')
  return out
}
export type UserDataInput = { pesoKg: string; largo: string; ancho: string; alto: string }
const positive = (v: string, max: number): number | null => { const n = Number(v.replace(',', '.').trim()); return v.trim() !== '' && Number.isFinite(n) && n > 0 && n <= max ? n : null }
/** Valida lo que el usuario escribió. Un campo vacío no se inventa: se deja como estaba. Medidas: o las tres, o ninguna. */
export function userDataProblem(input: UserDataInput): string | null {
  if (input.pesoKg.trim() !== '' && positive(input.pesoKg, 5000) === null) return 'El peso debe estar entre 0,01 y 5000 kg.'
  const dims = [input.largo, input.ancho, input.alto]
  const filled = dims.filter((v) => v.trim() !== '').length
  if (filled > 0 && filled < 3) return 'Indica largo, ancho y alto, o deja las tres medidas vacías.'
  if (filled === 3 && dims.some((v) => positive(v, 2000) === null)) return 'Las medidas deben estar entre 0,1 y 2000 cm.'
  return null
}
/** Aplica peso y/o medidas escritos por la persona (origen `usuario`). Si hay un problema o no hay nada escrito, devuelve el borrador sin cambios. */
export function setUserData(d: Draft, key: string, input: UserDataInput): Draft {
  if (userDataProblem(input) !== null) return d
  return { ...d, lines: d.lines.map((l) => {
    if (l.key !== key) return l
    let obj = l.obj
    const kg = positive(input.pesoKg, 5000)
    if (kg !== null) obj = { ...obj, peso_unitario_kg: { min: null, estimado: kg, max: null }, origen_peso: 'usuario' }
    const dims = [positive(input.largo, 2000), positive(input.ancho, 2000), positive(input.alto, 2000)]
    if (dims.every((v) => v !== null)) obj = { ...obj, medidas_cm: dims as [number, number, number], origen_medidas: 'usuario' }
    return { ...l, obj }
  }) }
}

// --- Medidas y peso escritos como texto libre (sin IA) ------------------------------------------------------------------------------
const NUM = '(\\d+(?:[.,]\\d+)?)'
const UNIT = '(cm|centimetros?|centímetros?|mts?|metros?|m)'
const toNumber = (v: string) => Number(v.replace(',', '.'))
const toCm = (value: string, unit: string | undefined): number | null => {
  const n = toNumber(value)
  if (!Number.isFinite(n) || n <= 0 || !unit) return null
  const cm = /^(cm|cent)/i.test(unit) ? n : n * 100
  return Math.round(cm * 10) / 10
}
const show = (n: number) => String(n).replace('.', ',')

/**
 * Interpreta SOLO expresiones inequívocas de medidas y/o peso en un texto. Devuelve valores para que la persona los REVISE y confirme en el formulario;
 * no los aplica. Nunca asume unidades: «180 x 90 x 76» sin unidad, o con dos posibles lecturas, no devuelve nada. No usa IA.
 *  - «180 x 90 x 76 cm», «180 × 90 × 76 centímetros», «1,8 x 0,9 x 0,76 m» (largo × ancho × alto, en ese orden)
 *  - «1.80 metros de largo, 90 cm de ancho y 76 cm de alto» (cada valor con su unidad y su etiqueta)
 *  - «pesa 45 kg» (una sola cifra en kg)
 */
export function parseMeasureText(raw: string): Partial<UserDataInput> | null {
  const text = raw.toLowerCase().replace(/\s+/g, ' ')
  const out: Partial<UserDataInput> = {}
  // Peso: una única cifra con kg/kilos.
  const weights = [...text.matchAll(new RegExp(`${NUM}\\s*(kg|kgs|kilos?|kilogramos?)(?![a-z])`, 'g'))]
  if (weights.length === 1) { const kg = toNumber(weights[0][1]); if (kg > 0 && kg <= 5000) out.pesoKg = show(kg) }
  // Medidas A: tres números separados por x / × / * / «por», con unidad al final (o en cada número).
  const triple = [...text.matchAll(new RegExp(`${NUM}\\s*${UNIT}?\\s*(?:x|×|\\*|por)\\s*${NUM}\\s*${UNIT}?\\s*(?:x|×|\\*|por)\\s*${NUM}\\s*${UNIT}?(?![a-z])`, 'g'))]
  if (triple.length === 1) {
    const m = triple[0]
    const units = [m[2], m[4], m[6]]
    const shared = units.find((u) => u) // si solo la última lleva unidad, vale para las tres; si hay unidades distintas, cada número usa la suya
    const distinct = new Set(units.filter(Boolean).map((u) => (/^(cm|cent)/.test(u as string) ? 'cm' : 'm')))
    if (shared && distinct.size === 1) {
      const dims = [toCm(m[1], shared), toCm(m[3], shared), toCm(m[5], shared)]
      if (dims.every((d) => d !== null && d <= 2000)) { out.largo = show(dims[0]!); out.ancho = show(dims[1]!); out.alto = show(dims[2]!) }
    }
  } else if (triple.length === 0) {
    // Medidas B: «<valor> <unidad> de largo/ancho/alto»; cada etiqueta una sola vez.
    const labelled = [...text.matchAll(new RegExp(`${NUM}\\s*${UNIT}\\s*de\\s*(largo|ancho|alto)`, 'g'))]
    const byLabel = new Map<string, number | null>()
    let repeated = false
    for (const m of labelled) { if (byLabel.has(m[3])) repeated = true; byLabel.set(m[3], toCm(m[1], m[2])) }
    if (!repeated && byLabel.size === 3 && [...byLabel.values()].every((d) => d !== null && d <= 2000)) {
      out.largo = show(byLabel.get('largo')!); out.ancho = show(byLabel.get('ancho')!); out.alto = show(byLabel.get('alto')!)
    }
  }
  return Object.keys(out).length ? out : null
}

/** Objeto exactamente como lo acepta el contrato (`extra="forbid"`): todos los campos conocidos, sin inventar ni vaciar ninguno. */
export function toPayloadObject(line: DraftLine): Json {
  const o = line.obj
  return {
    id: line.isNew ? null : o.id, grupo_id: o.grupo_id, catalogo_id: o.catalogo_id, nombre: o.nombre, categoria: o.categoria, cantidad: o.cantidad,
    medidas_cm: o.medidas_cm, origen_medidas: o.origen_medidas, contenido: o.contenido, peso_unitario_kg: o.peso_unitario_kg, origen_peso: o.origen_peso, requiere_revision: o.requiere_revision,
  }
}
export function buildConfirmPayload(d: Draft): Json {
  return { inventario: d.lines.map(toPayloadObject), ids_eliminados: [...new Set(d.removedIds)], confirmado: true }
}

/** Suma de lo que muestra el borrador (solo referencia visual; el cálculo oficial es del backend). Un peso desconocido no cuenta como cero visible. */
export function draftTotals(d: Draft): { weightKg: number; volumeM3: number; unknownWeight: number } {
  let weightKg = 0, volumeM3 = 0, unknownWeight = 0
  for (const { obj } of d.lines) {
    if (obj.peso_unitario_kg) weightKg += obj.peso_unitario_kg.estimado * obj.cantidad; else unknownWeight += 1
    if (obj.medidas_cm) volumeM3 += (obj.medidas_cm[0] * obj.medidas_cm[1] * obj.medidas_cm[2]) / 1_000_000 * obj.cantidad
  }
  return { weightKg, volumeM3, unknownWeight }
}

// --- Traslado ------------------------------------------------------------------------------------------------------------------------------

export function buildTraslado(t: Traslado): Json {
  const distancia = t.distancia_km
  return {
    origen: t.origen.trim(), destino: t.destino.trim(), distancia_km: distancia === null || !Number.isFinite(distancia) ? null : distancia,
    piso_origen: Math.max(0, Math.round(t.piso_origen || 0)), piso_destino: Math.max(0, Math.round(t.piso_destino || 0)),
    elevador_origen: t.elevador_origen, elevador_destino: t.elevador_destino, acceso: t.acceso || 'normal',
  }
}
/** Texto del campo de distancia → número o `null` (sin distancia no se inventa ninguna). Coma decimal admitida. */
export function parseDistance(input: string): number | null {
  const clean = input.trim().replace(',', '.')
  if (!clean) return null
  const value = Number(clean)
  return Number.isFinite(value) && value >= 0 && value <= 5000 ? value : NaN
}

export type TrasladoForm = { origin: string; destination: string; distance: string; floorO: string; floorD: string; liftO: boolean; liftD: boolean; access: string }
export const emptyTrasladoForm: TrasladoForm = { origin: '', destination: '', distance: '', floorO: '0', floorD: '0', liftO: false, liftD: false, access: 'normal' }
export const trasladoToForm = (t: Traslado): TrasladoForm => ({ origin: t.origen, destination: t.destino, distance: t.distancia_km === null ? '' : String(t.distancia_km), floorO: String(t.piso_origen), floorD: String(t.piso_destino), liftO: t.elevador_origen, liftD: t.elevador_destino, access: t.acceso })
/** Formulario → `Traslado` del contrato. Distancia vacía = `null` (pendiente; el backend pasará a revisión). Nada se inventa ni se fija en el código. */
export function formToTraslado(f: TrasladoForm): { ok: true; value: Traslado } | { ok: false; error: string } {
  if (!f.origin.trim() || !f.destination.trim()) return { ok: false, error: 'Indica el origen y el destino.' }
  const distance = parseDistance(f.distance)
  if (Number.isNaN(distance)) return { ok: false, error: 'La distancia debe ser un número de 0 a 5000 km.' }
  const floor = (v: string): number => v.trim() === '' ? 0 : Number(v)
  const [fo, fd] = [floor(f.floorO), floor(f.floorD)]
  if (![fo, fd].every((v) => Number.isInteger(v) && v >= 0 && v <= 100)) return { ok: false, error: 'Los pisos deben ser números enteros de 0 a 100 (0 = planta baja).' }
  return { ok: true, value: { origen: f.origin.trim(), destino: f.destination.trim(), distancia_km: distance, piso_origen: fo, piso_destino: fd, elevador_origen: f.liftO, elevador_destino: f.liftD, acceso: f.access || 'normal' } }
}
export const sameTraslado = (a: Traslado, b: Traslado): boolean => JSON.stringify(buildTraslado(a)) === JSON.stringify(buildTraslado(b))

// --- Fotografías y áreas -------------------------------------------------------------------------------------------------------------------

export type EvidencePhoto = { id: string; file: File; status: 'pending' | 'done'; key?: string }
export type EvidenceArea = { id: string; name: string; photos: EvidencePhoto[] }
/** `grupo_id` estable: el identificador del área, que no cambia aunque se renombre. */
export const groupIdForArea = (area: { id: string }): string => area.id

export function photoFormatProblem(file: { name: string; type: string }): string | null {
  const type = (file.type || '').toLowerCase()
  const ext = file.name.toLowerCase().split('.').pop() ?? ''
  if (FORMATOS_FOTO.includes(type)) return null
  if (!type && ['jpg', 'jpeg', 'png', 'webp'].includes(ext)) return null
  if (type === 'image/heic' || type === 'image/heif' || ext === 'heic' || ext === 'heif')
    return 'Esa foto está en formato HEIC/HEIF, que no se admite. Cambia la cámara a «Más compatible» (JPEG) o elige otra imagen.'
  return 'Formato no admitido. Usa una fotografía JPEG, PNG o WebP.'
}
/** ¿Cuántas fotos más caben en el área y en la cotización? Cuenta lo que hay en pantalla y lo que el backend ya registró (`sentInGroup`, `sentTotal`). */
export function photoRoom(areas: EvidenceArea[], area: EvidenceArea, sentInGroup = 0, sentTotal = 0): number {
  const total = areas.reduce((sum, a) => sum + a.photos.length, 0)
  return Math.max(0, Math.min(MAX_FOTOS_GRUPO - Math.max(area.photos.length, sentInGroup), MAX_FOTOS_COTIZACION - Math.max(total, sentTotal)))
}

// --- Idempotencia --------------------------------------------------------------------------------------------------------------------------

/**
 * Una clave por operación. La misma clave solo se reutiliza si se repite EXACTAMENTE la misma operación (misma huella) que quedó con resultado
 * desconocido; cualquier otra huella (otro inventario, otra versión tras PUT /traslado, otra foto, otra respuesta) obtiene una clave nueva.
 */
export function createKeyring(generate: () => string) {
  const pending = new Map<string, { fingerprint: string; key: string }>()
  return {
    keyFor(operation: string, fingerprint: string): string {
      const current = pending.get(operation)
      if (current && current.fingerprint === fingerprint) return current.key
      const key = generate(); pending.set(operation, { fingerprint, key }); return key
    },
    release(operation: string): void { pending.delete(operation) },
    has(operation: string): boolean { return pending.has(operation) },
  }
}

// --- URLs ----------------------------------------------------------------------------------------------------------------------------------

/** Resuelve `pdf_url`/`seguimiento_url` (relativas con `/api` o absolutas) contra el backend, sin duplicar `/api` ni apuntar a localhost en un teléfono. */
export function resolveBackendUrl(path: string | null | undefined, apiBase: string, pageOrigin: string): string | null {
  if (!path) return null
  const base = apiBase.replace(/\/$/, '')
  let backendOrigin: string
  try { backendOrigin = new URL(base, pageOrigin).origin } catch { backendOrigin = pageOrigin }
  const isLocal = (host: string) => host === 'localhost' || host === '127.0.0.1' || host === '[::1]'
  if (/^https?:\/\//i.test(path)) {
    try {
      const u = new URL(path)
      if (isLocal(u.hostname) && !isLocal(new URL(backendOrigin).hostname)) return backendOrigin + u.pathname + u.search
    } catch { return null }
    return path
  }
  const rel = path.startsWith('/') ? path : `/${path}`
  if (rel === '/api' || rel.startsWith('/api/')) return backendOrigin + rel
  return /^https?:\/\//i.test(base) ? base + rel : backendOrigin + base + rel
}

// --- Errores -------------------------------------------------------------------------------------------------------------------------------

const SENSITIVE = /OPENROUTER|API[_ ]?KEY|PANEL_TOKEN|AI_[A-Z_]{3,}|VITE_|Activity|laboratorio|credencial|token/i
const GENERIC_AI = 'No se pudo analizar la foto. Inténtalo de nuevo; si persiste, el negocio la revisará.'
const UNAVAILABLE = 'El análisis con IA no está disponible ahora.'
const LIMITS = 'Alcanzaste el máximo de fotos o intentos. Continúa con lo que tienes o pide revisión.'

/** Mensaje para la persona a partir de `error.codigo` (AI-010 §10.3). Nunca devuelve nombres de variables, llaves, tokens ni diagnósticos internos. */
export function friendlyError(codigo: string | undefined, status: number | undefined, serverMessage = '', fallback = 'No se pudo completar la solicitud.'): string {
  switch (codigo) {
    case 'modo_real_deshabilitado': case 'credenciales_ausentes': case 'modelo_no_autorizado': case 'configuracion_invalida': return UNAVAILABLE
    case 'registro_no_confiable': return 'El servicio no está disponible por ahora. Avisa al negocio.'
    case 'proveedor_timeout': return 'El análisis tardó demasiado. Puede haberse procesado: espera unos segundos y revisa antes de repetir; no se reenvía automáticamente.'
    case 'proveedor_autenticacion': case 'proveedor_cuota': case 'proveedor_servidor': case 'proveedor_conexion': case 'proveedor_solicitud_invalida': case 'proveedor_respuesta_invalida': return GENERIC_AI
    case 'limite_de_fotos': return 'Esta área ya tiene el máximo de 2 fotografías. Aclara con una descripción o continúa con lo que tienes.'
    case 'limite_fotos_cotizacion': return 'Alcanzaste el máximo de 6 fotografías por cotización. Continúa con lo que tienes.'
    case 'reintentos_agotados': case 'limite_llamadas_cotizacion': case 'limite_de_uso': return LIMITS
    case 'ocupado': return 'El servicio está atendiendo muchas solicitudes. Espera un momento antes de intentarlo de nuevo.'
    case 'operacion_en_curso': case 'grupo_ocupado': case 'solicitud_en_curso': return 'Todavía se está procesando la operación anterior. Espera unos segundos; no la envíes otra vez.'
    case 'foto_ya_analizada': return 'Esa fotografía ya se analizó en esta área. Elige otra foto distinta.'
    case 'imagen_formato_no_admitido': return 'Formato no admitido. Usa una fotografía JPEG, PNG o WebP.'
    case 'imagen_demasiado_grande': case 'cuerpo_demasiado_grande': return 'La fotografía pesa demasiado. Elige una más ligera o baja la resolución de la cámara.'
    case 'imagen_vacia': case 'imagen_requerida': return 'No se recibió la fotografía. Vuelve a elegirla.'
    case 'tiempo_de_recepcion_agotado': return 'La conexión fue demasiado lenta para subir la foto. Inténtalo de nuevo con mejor señal.'
    case 'confirmacion_degrada_datos': return 'El inventario enviado borraría datos ya registrados. Actualiza el inventario desde el servidor e inténtalo de nuevo.'
    case 'identificadores_invalidos': return 'El inventario no coincide con el guardado. Actualiza el inventario desde el servidor e inténtalo de nuevo.'
    case 'estado_incompatible': case 'estado_inconsistente': return 'La cotización cambió de estado. Actualizamos la información; revisa y continúa.'
    case 'idempotency_key_reutilizada': case 'clave_reutilizada': case 'clave_inconsistente': case 'clave_invalida': case 'idempotency_key_invalida': return 'No se pudo registrar la operación. Inténtalo de nuevo.'
    case 'accion_resuelta': return 'Esa pregunta ya fue respondida. Actualizamos la información.'
    case 'accion_no_encontrada': case 'accion_invalida': case 'metodo_no_permitido': return 'Esa respuesta no se admite para esta pregunta. Elige otra opción.'
    case 'cotizacion_no_encontrada': return 'No encontramos esa cotización. Crea una nueva.'
    case 'pdf_no_generado': return 'El PDF todavía no está disponible. Inténtalo en unos segundos.'
    case 'error_interno': return 'Ocurrió un error en el servicio. Inténtalo de nuevo en unos segundos.'
  }
  if (status === 404) return 'No se encontró el recurso solicitado.'
  if (status !== undefined && status >= 500) return 'El servicio no está disponible por ahora. Inténtalo de nuevo en unos segundos.'
  if (serverMessage && !SENSITIVE.test(serverMessage)) return serverMessage
  return fallback
}

/** Estados del backend → texto para la persona. */
export function stateLabel(estado: string): string {
  return ({ awaiting_images: 'Esperando fotografías', analyzing: 'Analizando', awaiting_information: 'Falta información', awaiting_confirmation: 'Por confirmar', manual_review: 'En revisión', calculating: 'Calculando', completed: 'Completada', failed: 'Fallida' } as Record<string, string>)[estado] ?? estado
}
