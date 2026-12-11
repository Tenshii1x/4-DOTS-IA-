export type InventoryItem = {
  id: string; name: string; quantity: number; icon: string
  unitVolumeM3?: number; unitWeightKg?: number; confidence?: number
  needsClarification?: boolean; approximateMatch?: boolean; requiresManualReview?: boolean
  reference?: string; matchType?: string; evidenceId?: string; groupId?: string
}
export type QuoteRequest = { serviceType: string; origin: string; destination: string }
export type AiUsage = { requestId?: string; provider: string; model: string; imagesAnalyzed: number; inputTokens: number; outputTokens: number; reportedCostUsd: number | null; estimatedCostUsd: number | null; costSource: 'reported' | 'estimated' | 'unknown'; responseSeconds: number | null }
export type Quote = { id: string; volumeM3: number; weightKg: number; vehicle: string; vehicleCapacityM3?: number; helpers: number; minPrice: number; maxPrice: number; currency?: string; createdAt?: string; inventory?: InventoryItem[]; ai?: AiUsage }
export type AdminRequest = { id: string; customer: string; createdAt: string; status: string; images: number; aiCost: number | null; estimatedAiCost: number | null; vehicle: string; priceRange: string }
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
const mockMode = (import.meta.env.VITE_API_MODE || 'mock') === 'mock'
export const demoInventory: InventoryItem[] = [
  { id: 'sofa', name: 'Sofá (3 plazas)', quantity: 1, icon: '🛋️', unitVolumeM3: 1.8, unitWeightKg: 75 },
  { id: 'table', name: 'Mesa de comedor', quantity: 1, icon: '🪑', unitVolumeM3: 1.2, unitWeightKg: 35 },
  { id: 'tv', name: 'Televisor', quantity: 1, icon: '📺', unitVolumeM3: .15, unitWeightKg: 12 },
  { id: 'boxes', name: 'Caja cerrada', quantity: 2, icon: '📦', unitVolumeM3: .18, unitWeightKg: 18, needsClarification: true },
]

const demoDashboard: AdminDashboard = {
  metrics: { processed: 1284, photos: 3651, aiCost: 18.42, estimatedAiCost: 2.18, averageCost: .014, responseSeconds: 3.8 },
  ai: { provider: 'Gemini / OpenRouter', model: 'gemini-2.0-flash', inputTokens: 391200, outputTokens: 52700, totalCost: 18.42, estimatedCost: 2.18, unknownCostCount: 0, responseSeconds: 3.8 },
  trend: ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'].map((label, i) => ({ label, cost: .15 + i * .08, quotes: 18 + i * 3 })),
  distribution: [{ label: 'Reconocimiento de imágenes', amount: 12.6, color: '#3b82f6' }, { label: 'Aclaraciones', amount: 5.82, color: '#22c55e' }],
  recent: [
    { id: 'COT-10458', customer: 'María Rodríguez', createdAt: 'Hoy, 10:42', status: 'Completada', images: 4, aiCost: .02, estimatedAiCost: .003, vehicle: 'Camión mediano', priceRange: '₡120.000 – ₡160.000' },
    { id: 'COT-10457', customer: 'Carlos Méndez', createdAt: 'Hoy, 09:18', status: 'En revisión', images: 3, aiCost: null, estimatedAiCost: .002, vehicle: 'Por confirmar', priceRange: 'Pendiente' },
  ],
}
export { demoDashboard }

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
    id: str(item.objeto_id ?? item.id ?? item.referencia, crypto.randomUUID()),
    name: str(item.nombre ?? item.name ?? item.descripcion, 'Artículo'), quantity: n(item.cantidad_confirmada ?? item.cantidad ?? item.quantity, 1),
    icon: str(item.icono ?? item.icon, '📦'), unitVolumeM3: nullableNumber(item.volumen_unitario_m3 ?? item.volumen_m3 ?? item.unitVolumeM3) ?? undefined,
    unitWeightKg: nullableNumber(item.peso_unitario_kg ?? item.peso_kg ?? item.unitWeightKg) ?? undefined,
    confidence: nullableNumber(item.confianza ?? item.confidence) ?? undefined,
    needsClarification: Boolean(item.requiere_aclaracion ?? item.needsClarification),
    approximateMatch: Boolean(item.referencia_aproximada ?? item.coincidencia_aproximada ?? item.approximateMatch),
    requiresManualReview: Boolean(item.requiere_revision_manual ?? item.requiresManualReview),
    reference: str(item.referencia_catalogo ?? item.reference) || undefined,
    matchType: str(item.tipo_coincidencia ?? item.matchType) || undefined,
    evidenceId: str(item.evidencia_id ?? item.evidenceId) || undefined, groupId: str(item.grupo_id ?? item.groupId) || undefined,
  }))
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
  return { id: str(v.cotizacion_id ?? v.id, fallbackId), volumeM3: n(cost.volumen_total_m3 ?? cost.volumeM3), weightKg: n(cost.peso_total_kg ?? cost.weightKg),
    vehicle: str(cost.vehiculo_recomendado ?? cost.vehicle, 'Por confirmar'), helpers: n(cost.ayudantes ?? cost.helpers),
    minPrice: n(cost.precio_minimo ?? cost.minPrice), maxPrice: n(cost.precio_maximo ?? cost.maxPrice),
    ai: v.consumo_ia || v.ai ? usageFrom(v.consumo_ia ?? v.ai) : undefined, inventory: inventoryFrom(v.inventario ?? v.inventory),
    createdAt: str(v.creado_en ?? v.createdAt) || undefined, currency: str(v.moneda ?? v.currency) || undefined, vehicleCapacityM3: nullableNumber(cost.capacidad_vehiculo_m3 ?? cost.vehicleCapacityM3) ?? undefined }
}
function mapAdminRequest(v: Json): AdminRequest {
  const cost = costFields(v)
  return { id: str(v.cotizacion_id ?? v.id), customer: str(v.cliente ?? v.customer, 'Cliente'), createdAt: str(v.creado_en ?? v.createdAt), status: str(v.estado ?? v.status, 'Pendiente'), images: n(v.fotografias ?? v.images), aiCost: cost.reportedCostUsd, estimatedAiCost: cost.estimatedCostUsd, vehicle: str(v.vehiculo ?? v.vehicle, 'Por confirmar'), priceRange: str(v.rango_precio ?? v.priceRange, 'Pendiente') }
}
function mapDashboard(v: Json): AdminDashboard {
  const metrics = v.metricas ?? v.metrics ?? {}, ai = v.consumo_ia ?? v.ai ?? {}
  const metricCosts = costFields(metrics), aiCosts = costFields(ai)
  return { metrics: { processed: n(metrics.cotizaciones_procesadas ?? metrics.processed), photos: n(metrics.fotografias_analizadas ?? metrics.photos), aiCost: metricCosts.reportedCostUsd, estimatedAiCost: metricCosts.estimatedCostUsd, averageCost: nullableNumber(metrics.costo_promedio_usd ?? metrics.averageCost), responseSeconds: n(metrics.tiempo_respuesta_promedio_s ?? metrics.responseSeconds) },
    ai: { provider: str(ai.proveedor ?? ai.provider, 'No informado'), model: str(ai.modelo ?? ai.model, 'No informado'), inputTokens: n(ai.tokens_entrada ?? ai.inputTokens), outputTokens: n(ai.tokens_salida ?? ai.outputTokens), totalCost: aiCosts.reportedCostUsd, estimatedCost: aiCosts.estimatedCostUsd, unknownCostCount: n(ai.costos_desconocidos ?? ai.unknownCostCount), responseSeconds: n(ai.tiempo_respuesta_promedio_s ?? ai.responseSeconds) },
    trend: (v.tendencia ?? v.trend ?? []).map((x: Json) => ({ label: str(x.etiqueta ?? x.label), cost: n(x.costo_reportado_usd ?? x.costo ?? x.cost), quotes: n(x.cotizaciones ?? x.quotes) })),
    distribution: (v.distribucion ?? v.distribution ?? []).map((x: Json, i: number) => ({ label: str(x.etiqueta ?? x.label), amount: n(x.costo_reportado_usd ?? x.costo ?? x.amount), color: str(x.color, ['#3b82f6', '#22c55e', '#f59e0b'][i % 3]) })),
    recent: (v.recientes ?? v.recent ?? []).map(mapAdminRequest) }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try { response = await fetch(`${baseUrl}${path}`, { ...init, credentials: 'include', headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...init?.headers } }) }
  catch { throw new ApiError('No se recibió respuesta del servidor. El resultado de la operación puede ser desconocido; reintenta la misma acción.', true) }
  if (!response.ok) {
    const uncertain = response.status === 408 || response.status === 429 || response.status >= 500
    let message = `No se pudo completar la solicitud (${response.status}).`
    try { const body = await response.json(); message = str(body.detail ?? body.message, message) } catch { /* response body is optional */ }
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
  mode: mockMode ? 'mock' as const : 'api' as const,
  async createRequest(data: QuoteRequest) {
    if (mockMode) return { id: `COT-${Date.now().toString().slice(-6)}` }
    const v = await request<Json>('/cotizaciones', { method: 'POST', body: JSON.stringify({ tipo_servicio: data.serviceType, origen: data.origin, destino: data.destination }) })
    return { id: str(v.cotizacion_id ?? v.id) }
  },
  async analyzePhotos(requestId: string, photos: File[], area = '', actionId = stableAction(`analyze:${requestId}`)) {
    if (mockMode) return { inventory: demoInventory.map((item) => ({ ...item })), requestId: `demo-${actionId}` }
    const body = new FormData(); body.append('area', area); photos.forEach((photo) => body.append('fotos', photo))
    const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/analizar`, { method: 'POST', body, headers: actionHeaders(actionId) }); finishAction(`analyze:${requestId}`)
    return { inventory: inventoryFrom(v), requestId: str(v.request_id ?? v.intento_id) || undefined }
  },
  async submitClarification(requestId: string, data: { kind: string; description?: string; approximateWeightKg?: number; photos: File[] }, actionId = stableAction(`respond:${requestId}`)) {
    if (mockMode) return { inventory: demoInventory.map((item) => ({ ...item, needsClarification: false })), requestId: `demo-${actionId}` }
    const body = new FormData(); body.append('tipo_respuesta', data.kind); if (data.description) body.append('descripcion', data.description); if (data.approximateWeightKg) body.append('peso_aproximado_kg', String(data.approximateWeightKg)); data.photos.forEach((photo) => body.append('fotos', photo))
    const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/responder`, { method: 'POST', body, headers: actionHeaders(actionId) }); finishAction(`respond:${requestId}`)
    return { inventory: inventoryFrom(v), requestId: str(v.request_id ?? v.intento_id) || undefined }
  },
  async updateInventory(requestId: string, inventory: InventoryItem[], notes: string, actionId = stableAction(`confirm:${requestId}`)) {
    if (mockMode) return { inventory }
    const v = await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/confirmar`, { method: 'POST', headers: actionHeaders(actionId), body: JSON.stringify({ acciones: inventory.map((item) => ({ accion: 'confirmar_cantidad', objeto_id: item.id, cantidad_confirmada: item.quantity })), notas: notes }) }); finishAction(`confirm:${requestId}`)
    const confirmed = inventoryFrom(v); return { inventory: confirmed.length ? confirmed : inventory, requestId: str(v.request_id ?? v.intento_id) || undefined }
  },
  async getQuote(requestId: string, inventory?: InventoryItem[], imageCount?: number) {
    if (mockMode) return { id: requestId, volumeM3: 12.8, weightKg: 680, vehicle: 'Camión mediano (16 m³)', helpers: 3, minPrice: 120000, maxPrice: 160000, ai: usageFrom({ provider: 'Gemini / OpenRouter', model: 'gemini-2.0-flash', imagesAnalyzed: imageCount ?? 0, inputTokens: 12500, outputTokens: 1200, reportedCostUsd: null, estimatedCostUsd: .0034, responseSeconds: 3.2 }) }
    const v = await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}/calculo`)
    const quote = mapQuote(v, requestId); if (inventory?.length && !quote.volumeM3) quote.volumeM3 = inventory.reduce((s, x) => s + (x.unitVolumeM3 ?? 0) * x.quantity, 0); return quote
  },
  async downloadQuotePdf(requestId: string): Promise<Blob | null> { if (mockMode) return null; const r = await fetch(`${baseUrl}/cotizaciones/${encodeURIComponent(requestId)}/pdf`, { credentials: 'include' }); if (!r.ok) throw new ApiError(`No se pudo descargar el PDF (${r.status}).`); return r.blob() },
  async requestService(requestId: string) { if (mockMode) return { reference: `SOL-${requestId.replace(/\D/g, '')}` }; const v = await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}/solicitar-servicio`, { method: 'POST', body: '{}' }); return { reference: str(v.referencia ?? v.reference) } },
  async getAdminDashboard(range: string) { if (mockMode) return demoDashboard; return mapDashboard(await request<Json>(`/admin/dashboard?range=${encodeURIComponent(range)}`)) },
  async getAdminRequests() { if (mockMode) return demoDashboard.recent; const v = await request<any>('/admin/solicitudes'); return (Array.isArray(v) ? v : v.solicitudes ?? []).map(mapAdminRequest) },
  async updateAdminSettings(settings: { businessName: string; currency: string; notificationsEnabled: boolean }) { if (mockMode) return; return request('/admin/configuracion', { method: 'PUT', body: JSON.stringify({ nombre_negocio: settings.businessName, moneda: settings.currency, notificaciones_habilitadas: settings.notificationsEnabled }) }) },
}
