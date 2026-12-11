export type InventoryItem = {
  id: string; name: string; quantity: number; icon: string
  unitVolumeM3?: number; unitWeightKg?: number; confidence?: number
  needsClarification?: boolean; approximateMatch?: boolean; requiresManualReview?: boolean
  reference?: string; matchType?: string; evidenceId?: string; groupId?: string; actionId?: string
  measurementsCm?: [number, number, number]; weightMinKg?: number | null; weightMaxKg?: number | null
}
export type QuoteRequest = { serviceType: string; origin: string; destination: string }
export type AiUsage = { requestId?: string; provider: string; model: string; imagesAnalyzed: number; inputTokens: number; outputTokens: number; reportedCostUsd: number | null; estimatedCostUsd: number | null; costSource: 'reported' | 'estimated' | 'unknown'; responseSeconds: number | null }
export type Quote = { id: string; volumeM3: number; weightKg: number; vehicle: string; vehicleCapacityM3?: number; helpers: number; minPrice: number; maxPrice: number; currency?: string; createdAt?: string; inventory?: InventoryItem[]; ai?: AiUsage }
export type AdminRequest = { id: string; customer: string; createdAt: string; status: string; images: number | null; aiCost: number | null; estimatedAiCost: number | null; vehicle: string; priceRange: string }
export type AdminDashboard = {
  metrics: { processed: number; photos: number; aiCost: number | null; estimatedAiCost: number | null; averageCost: number | null; responseSeconds: number }
  ai: { provider: string; model: string; inputTokens: number; outputTokens: number; totalCost: number | null; estimatedCost: number | null; unknownCostCount: number; responseSeconds: number }
  trend: Array<{ label: string; cost: number; quotes: number }>
  distribution: Array<{ label: string; amount: number; color: string }>
  recent: AdminRequest[]
}

export class ApiError extends Error {
  constructor(message: string, readonly outcomeUnknown = false, readonly status?: number) { super(message); this.name = 'ApiError' }
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
export const emptyDashboard: AdminDashboard = {
  metrics: { processed: 0, photos: 0, aiCost: null, estimatedAiCost: null, averageCost: null, responseSeconds: 0 },
  ai: { provider: '—', model: '—', inputTokens: 0, outputTokens: 0, totalCost: null, estimatedCost: null, unknownCostCount: 0, responseSeconds: 0 },
  trend: [], distribution: [], recent: [],
}

type Json = Record<string, any>
const n = (v: unknown, fallback = 0): number => typeof v === 'number' && Number.isFinite(v) ? v : fallback
const nullableNumber = (v: unknown): number | null => typeof v === 'number' && Number.isFinite(v) ? v : null
const str = (v: unknown, fallback = ''): string => typeof v === 'string' ? v : fallback
function costFields(value: Json) {
  const reportedCostUsd = nullableNumber(value.costo_reportado_usd ?? value.reported_cost_usd ?? value.reportedCostUsd)
  const estimatedCostUsd = nullableNumber(value.costo_estimado_usd ?? value.estimated_cost_usd ?? value.estimatedCostUsd)
  return { reportedCostUsd, estimatedCostUsd, costSource: reportedCostUsd !== null ? 'reported' as const : estimatedCostUsd !== null ? 'estimated' as const : 'unknown' as const }
}
function inventoryFrom(raw: any): InventoryItem[] {
  const rows = Array.isArray(raw) ? raw : raw?.inventario ?? raw?.inventory ?? raw?.objetos ?? []
  return rows.map((item: Json) => ({
    id: str(item.id ?? item.objeto_id ?? item.catalogo_id, crypto.randomUUID()),
    name: str(item.nombre ?? item.name ?? item.descripcion, 'Artículo'), quantity: n(item.cantidad_confirmada ?? item.cantidad ?? item.quantity, 1),
    icon: str(item.icono ?? item.icon, '📦'), unitVolumeM3: nullableNumber(item.volumen_unitario_m3 ?? item.volumen_m3 ?? item.unitVolumeM3) ?? (Array.isArray(item.medidas_cm) ? item.medidas_cm.reduce((a: number, b: number) => a * n(b), 1) / 1_000_000 : undefined),
    unitWeightKg: nullableNumber(item.peso_unitario_kg?.estimado ?? item.peso_kg ?? item.unitWeightKg) ?? undefined,
    confidence: nullableNumber(item.confianza ?? item.confidence) ?? undefined,
    needsClarification: Boolean(item.requiere_aclaracion ?? item.needsClarification),
    approximateMatch: Boolean(item.referencia_aproximada ?? item.coincidencia_aproximada ?? item.approximateMatch),
    requiresManualReview: Boolean(item.requiere_revision ?? item.requiere_revision_manual ?? item.requiresManualReview),
    reference: str(item.catalogo_id ?? item.referencia_catalogo ?? item.reference ?? (item.volumen_m3 != null ? item.id : undefined)) || undefined,
    matchType: str(item.tipo_coincidencia ?? item.matchType) || undefined,
    evidenceId: str(item.evidencia_id ?? item.evidenceId) || undefined, groupId: str(item.grupo_id ?? item.groupId) || undefined,
    measurementsCm: Array.isArray(item.medidas_cm) && item.medidas_cm.length === 3 ? item.medidas_cm as [number, number, number] : undefined,
    weightMinKg: nullableNumber(item.peso_unitario_kg?.min), weightMaxKg: nullableNumber(item.peso_unitario_kg?.max),
  }))
}
function analysisInventory(v: Json): InventoryItem[] {
  const actions = v.acciones_requeridas ?? v.acciones_pendientes ?? []
  const pending = new Map<string, string>(actions.filter((action: Json) => action.objeto_id).map((action: Json) => [action.objeto_id, action.id]))
  return inventoryFrom(v.objetos ?? v.inventario ?? v.inventory).map((item) => ({ ...item, actionId: pending.get(item.id), needsClarification: item.needsClarification || pending.has(item.id) }))
}
function usageFrom(value: Json = {}): AiUsage {
  return { requestId: str(value.request_id ?? value.intento_id ?? value.requestId) || undefined,
    provider: str(value.proveedor ?? value.provider, 'No informado'), model: str(value.modelo_efectivo ?? value.modelo ?? value.model, 'No informado'),
    imagesAnalyzed: n(value.imagenes_analizadas ?? value.imagesAnalyzed), inputTokens: n(value.tokens_entrada ?? value.input_tokens ?? value.inputTokens),
    outputTokens: n(value.tokens_salida ?? value.output_tokens ?? value.outputTokens), ...costFields(value),
    responseSeconds: nullableNumber(value.tiempo_respuesta_s ?? value.response_seconds ?? value.responseSeconds) }
}
function mapQuote(v: Json, fallbackId: string): Quote {
  const cost = v.calculo ?? v.cotizacion ?? v
  return { id: str(v.cotizacion_id ?? v.id, fallbackId), volumeM3: n(cost.volumen_m3 ?? cost.volumen_total_m3 ?? cost.volumeM3), weightKg: n(cost.peso_estimado_kg ?? cost.peso_total_kg ?? cost.weightKg),
    vehicle: str(cost.vehiculo?.nombre ?? cost.vehiculo_recomendado ?? cost.vehicle, 'Por confirmar'), helpers: n(cost.ayudantes ?? cost.helpers),
    minPrice: n(cost.precio?.min ?? cost.precio_minimo ?? cost.minPrice), maxPrice: n(cost.precio?.max ?? cost.precio_maximo ?? cost.maxPrice),
    ai: v.consumo_ia || v.ai ? usageFrom(v.consumo_ia ?? v.ai) : undefined, inventory: inventoryFrom(v.inventario ?? v.inventory),
    createdAt: str(v.creado_en ?? v.createdAt) || undefined, currency: str(cost.precio?.moneda ?? v.moneda ?? v.currency) || 'USD', vehicleCapacityM3: nullableNumber(cost.vehiculo?.capacidad_m3 ?? cost.capacidad_vehiculo_m3 ?? cost.vehicleCapacityM3) ?? undefined }
}
function mapAdminRequest(v: Json): AdminRequest {
  const state = str(v.estado ?? v.status)
  const status: Record<string, string> = { completed: 'Completada', manual_review: 'En revisión', failed: 'Fallida', awaiting_images: 'Pendiente', awaiting_information: 'En proceso', awaiting_confirmation: 'En proceso', analyzing: 'En proceso', calculating: 'En proceso' }
  return { id: str(v.cotizacion_id ?? v.id), customer: str(v.cliente ?? v.customer, 'No informado por API'), createdAt: str(v.creado_en ?? v.createdAt), status: status[state] ?? state, images: nullableNumber(v.fotografias ?? v.images), aiCost: null, estimatedAiCost: null, vehicle: 'Consultar detalle', priceRange: 'Consultar detalle' }
}
async function request<T>(path: string, init?: RequestInit, panelTokenOverride?: string): Promise<T> {
  let response: Response
  const token = panelTokenOverride ?? sessionStorage.getItem('cotiza-panel-token')
  const protectedRoute = path.startsWith('/cotizaciones?') || path.startsWith('/consumo-ia') || path.startsWith('/casos')
  try { response = await fetch(`${baseUrl}${path}`, { ...init, headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...(protectedRoute && token ? { 'X-Panel-Token': token } : {}), ...init?.headers } }) }
  catch { throw new ApiError('No se recibió respuesta del servidor. El resultado de la operación puede ser desconocido; reintenta la misma acción.', true) }
  if (!response.ok) {
    const uncertain = response.status === 408 || response.status === 429 || response.status >= 500
    let message = `No se pudo completar la solicitud (${response.status}).`
    try { const body = await response.json(); message = str(body.error?.mensaje ?? body.detail ?? body.message, message) } catch { /* response body is optional */ }
    if (response.status === 404 && path.startsWith('/ai/')) {
      message = path.includes('/analizar')
        ? 'El backend todavía no publica la ruta de análisis de fotos. Las imágenes no fueron analizadas.'
        : path.includes('/responder')
          ? 'El backend todavía no publica la ruta para enviar aclaraciones.'
          : path.includes('/confirmar')
            ? 'El backend todavía no publica la ruta para confirmar el inventario y calcular la cotización.'
            : 'El backend todavía no publica esta ruta del agente de IA.'
    }
    if (response.status === 503 && path.startsWith('/ai/')) message = 'La ruta del agente respondió, pero el backend no tiene habilitado o configurado el proveedor de análisis.'
    if (response.status === 503 && path.startsWith('/cotizaciones?')) message = 'El panel no está habilitado en el backend. Configura PANEL_TOKEN en el entorno del servidor.'
    throw new ApiError(message + (uncertain ? ' El resultado puede ser desconocido.' : ''), uncertain, response.status)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
function actionHeaders(actionId: string): HeadersInit { return { 'Idempotency-Key': actionId, 'X-Client-Action-ID': actionId } }
function newActionId(): string { return crypto.randomUUID() }
const pendingActions = new Map<string, string>()
function stableAction(key: string): string { const value = pendingActions.get(key) ?? newActionId(); pendingActions.set(key, value); return value }
function finishAction(key: string): void { pendingActions.delete(key) }

export const api = {
  mode: 'api' as const,
  async createRequest(data: QuoteRequest) {
    const v = await request<Json>('/cotizaciones', { method: 'POST', body: JSON.stringify({ tipo_servicio: data.serviceType, traslado: { origen: data.origin, destino: data.destination } }) })
    return { id: str(v.cotizacion_id) }
  },
  async analyzePhotos(requestId: string, photos: File[], area = '', groupId?: string) {
    const actionKey = `analyze:${requestId}`
    const responses: Json[] = []
    const zone = area.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '') || 'inventario'
    for (const [index, photo] of photos.entries()) {
      const group = groupId || `${zone}-${index + 1}`
      const body = new FormData(); body.append('grupo_id', group); body.append('fotos', photo)
      const key = `${actionKey}:${group}`
      const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/analizar`, { method: 'POST', body, headers: actionHeaders(stableAction(key)) })
      finishAction(key); responses.push(v)
    }
    finishAction(actionKey)
    return { inventory: responses.flatMap(analysisInventory), requestId: str(responses.at(-1)?.request_id ?? responses.at(-1)?.intento_id) || undefined }
  },
  async submitClarification(requestId: string, data: { kind: string; actionId: string; groupId?: string; description?: string; approximateWeightKg?: number; photos: File[] }, actionId = stableAction(`respond:${requestId}`)) {
    if (data.photos.length) return this.analyzePhotos(requestId, data.photos, 'inventario', data.groupId)
    const body = { accion_id: data.actionId, metodo: data.kind === 'weight' ? 'peso_manual' : data.kind === 'unknown' ? 'desconocido' : 'descripcion', ...(data.description ? { descripcion: data.description } : {}), ...(data.approximateWeightKg ? { peso_unitario_kg: data.approximateWeightKg } : {}) }
    const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/responder`, { method: 'POST', body: JSON.stringify(body), headers: actionHeaders(actionId) }); finishAction(`respond:${requestId}`)
    return { inventory: analysisInventory(v), requestId: str(v.request_id ?? v.intento_id) || undefined }
  },
  async updateInventory(requestId: string, inventory: InventoryItem[], actionId = stableAction(`confirm:${requestId}`)) {
    const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/confirmar`, { method: 'POST', headers: actionHeaders(actionId), body: JSON.stringify({ inventario: inventory.map((item) => ({ id: item.id.startsWith('obj-') ? item.id : null, grupo_id: item.groupId ?? 'inventario', catalogo_id: item.reference ?? null, nombre: item.name, cantidad: item.quantity, medidas_cm: item.measurementsCm ?? null, origen_medidas: item.measurementsCm ? 'catalogo' : 'desconocido', contenido: null, peso_unitario_kg: item.unitWeightKg == null ? null : { min: item.weightMinKg ?? null, estimado: item.unitWeightKg, max: item.weightMaxKg ?? null }, origen_peso: item.unitWeightKg == null ? 'desconocido' : 'catalogo', requiere_revision: Boolean(item.requiresManualReview || item.needsClarification) })), confirmado: true }) }); finishAction(`confirm:${requestId}`)
    const confirmed = inventoryFrom(v); return { inventory: confirmed.length ? confirmed : inventory, requestId: str(v.request_id ?? v.intento_id) || undefined }
  },
  async getQuote(requestId: string) {
    const v = await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}`)
    if (v.estado !== 'completed' || !v.precio) throw new ApiError(str(v.motivo, `La cotización todavía está en estado «${str(v.estado, 'desconocido')}».`))
    return mapQuote(v, requestId)
  },
  async downloadQuotePdf(requestId: string): Promise<Blob> { const r = await fetch(`${baseUrl}/cotizaciones/${encodeURIComponent(requestId)}/pdf`); if (!r.ok) throw new ApiError(`No se pudo descargar el PDF (${r.status}).`); return r.blob() },
  async requestService(requestId: string) { const v = await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}/caso`, { method: 'POST', body: '{}' }); return { reference: str(v.caso_id) } },
  async getServices() { return request<Json[]>('/tipos-servicio') },
  async getCatalog(serviceType = 'mudanza') { return inventoryFrom(await request<Json[]>(`/catalogo?tipo_servicio=${encodeURIComponent(serviceType)}`)) },
  async getVehicles() { return request<Json[]>('/vehiculos') },
  setPanelToken(token: string) { sessionStorage.setItem('cotiza-panel-token', token) },
  async verifyPanelToken(token: string) { await request('/cotizaciones?limite=1', undefined, token); this.setPanelToken(token) },
  async getAdminRequests() { const v = await request<any>('/cotizaciones?limite=200'); return (Array.isArray(v) ? v : []).map(mapAdminRequest) },
  async getAdminAiUsage() { return request<Json>('/consumo-ia') },
  async getAdminDashboard(): Promise<AdminDashboard> {
    const [recent, usage] = await Promise.all([this.getAdminRequests(), this.getAdminAiUsage()])
    const real = usage.real ?? {}
    const reported = nullableNumber(real.costo_reportado_usd)
    const estimated = nullableNumber(real.costo_estimado_usd)
    return { metrics: { processed: recent.length, photos: n(real.imagenes), aiCost: reported, estimatedAiCost: estimated, averageCost: null, responseSeconds: 0 },
      ai: { provider: 'Ver eventos de consumo', model: 'Ver eventos de consumo', inputTokens: n(real.tokens_entrada), outputTokens: n(real.tokens_salida), totalCost: reported, estimatedCost: estimated, unknownCostCount: n(real.llamadas_sin_costo), responseSeconds: 0 },
      trend: [], distribution: [], recent }
  },
}
