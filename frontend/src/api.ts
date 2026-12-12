import { friendlyError, parseCatalogItem, parseSession, resolveBackendUrl, type CatalogItem, type Json as JsonT, type Session, type Traslado, buildTraslado } from './agentModel.ts'

export type InventoryItem = {
  id: string; name: string; quantity: number; icon: string
  unitVolumeM3?: number; unitWeightKg?: number; confidence?: number
  needsClarification?: boolean; approximateMatch?: boolean; requiresManualReview?: boolean
  reference?: string; matchType?: string; evidenceId?: string; groupId?: string; actionId?: string
  measurementsCm?: [number, number, number]; weightMinKg?: number | null; weightMaxKg?: number | null
}
export type Quote = {
  id: string; volumeM3: number | null; weightKg: number | null; vehicle: string; vehicleCapacityM3?: number; helpers: number | null; minPrice: number; maxPrice: number; currency: string
  casoId?: string; pdfUrl?: string; trackingUrl?: string
}
export type AdminRequest = { id: string; customer: string; createdAt: string; status: string; images: number | null; aiCost: number | null; estimatedAiCost: number | null; vehicle: string; priceRange: string }
export type AdminDashboard = {
  metrics: { processed: number; photos: number; aiCost: number | null; estimatedAiCost: number | null; averageCost: number | null; responseSeconds: number }
  ai: { provider: string; model: string; inputTokens: number; outputTokens: number; totalCost: number | null; estimatedCost: number | null; unknownCostCount: number; responseSeconds: number }
  trend: Array<{ label: string; cost: number; quotes: number }>
  distribution: Array<{ label: string; amount: number; color: string }>
  recent: AdminRequest[]
}

export class ApiError extends Error {
  readonly outcomeUnknown: boolean; readonly status?: number; readonly codigo?: string; readonly detalles?: unknown
  constructor(message: string, outcomeUnknown = false, status?: number, codigo?: string, detalles?: unknown) {
    super(message); this.name = 'ApiError'; this.outcomeUnknown = outcomeUnknown; this.status = status; this.codigo = codigo; this.detalles = detalles
  }
}

let baseUrl = (import.meta.env?.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
/** Solo para pruebas de integración fuera del navegador (Node): fija el origen del backend. */
export function setApiBaseUrl(url: string): void { baseUrl = url.replace(/\/$/, '') }
export const emptyDashboard: AdminDashboard = {
  metrics: { processed: 0, photos: 0, aiCost: null, estimatedAiCost: null, averageCost: null, responseSeconds: 0 },
  ai: { provider: '—', model: '—', inputTokens: 0, outputTokens: 0, totalCost: null, estimatedCost: null, unknownCostCount: 0, responseSeconds: 0 },
  trend: [], distribution: [], recent: [],
}

type Json = JsonT
const n = (v: unknown, fallback = 0): number => typeof v === 'number' && Number.isFinite(v) ? v : fallback
const nullableNumber = (v: unknown): number | null => typeof v === 'number' && Number.isFinite(v) ? v : null
const str = (v: unknown, fallback = ''): string => typeof v === 'string' ? v : fallback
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
function mapQuote(v: Json, fallbackId: string): Quote {
  const vehicle = v.vehiculo
  return {
    id: str(v.cotizacion_id, fallbackId), volumeM3: nullableNumber(v.volumen_m3), weightKg: nullableNumber(v.peso_estimado_kg),
    vehicle: str(vehicle?.nombre, 'Por confirmar'), vehicleCapacityM3: nullableNumber(vehicle?.capacidad_m3) ?? undefined, helpers: nullableNumber(v.ayudantes),
    minPrice: n(v.precio?.min), maxPrice: n(v.precio?.max), currency: str(v.precio?.moneda, 'USD'),
    casoId: str(v.caso_id) || undefined, pdfUrl: resolveBackendUrl(str(v.pdf_url) || null, baseUrl, window.location.origin) ?? undefined,
    trackingUrl: resolveBackendUrl(str(v.seguimiento_url) || null, baseUrl, window.location.origin) ?? undefined,
  }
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
  catch { throw new ApiError('No se recibió respuesta del servidor. Es posible que la operación sí se haya procesado: comprueba tu conexión y repite la misma acción.', true) }
  if (!response.ok) {
    const uncertain = response.status === 408 || response.status === 429 || response.status >= 500
    let codigo: string | undefined, serverMessage = '', detalles: unknown
    try { const body = await response.json(); codigo = str(body.error?.codigo) || undefined; serverMessage = str(body.error?.mensaje ?? body.detail ?? body.message); detalles = body.error?.detalles } catch { /* el cuerpo es opcional */ }
    let message = friendlyError(codigo, response.status, serverMessage, `No se pudo completar la solicitud (${response.status}).`)
    if (path.startsWith('/cotizaciones?') || path.startsWith('/consumo-ia')) {
      if (response.status === 503) message = 'El panel no está habilitado en el backend. Configura el acceso del panel en el servidor.'
      else if (response.status === 401 || response.status === 403) message = 'El token no fue aceptado.'
    }
    if (codigo || response.status >= 400) console.warn('[API]', init?.method ?? 'GET', path.split('?')[0], response.status, codigo ?? '', detalles ?? '')
    throw new ApiError(message + (uncertain && response.status !== 503 ? ' El resultado puede ser desconocido.' : ''), uncertain, response.status, codigo, detalles)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
function actionHeaders(actionId: string): HeadersInit { return { 'Idempotency-Key': actionId, 'X-Client-Action-ID': actionId } }
export const newKey = (): string => crypto.randomUUID()
export const resolveUrl = (path: string | null | undefined): string | null => resolveBackendUrl(path, baseUrl, window.location.origin)

export const api = {
  mode: 'api' as const,
  async createRequest(data: { serviceType: string; traslado: Traslado }) {
    const v = await request<Json>('/cotizaciones', { method: 'POST', body: JSON.stringify({ tipo_servicio: data.serviceType, traslado: buildTraslado(data.traslado) }) })
    return { id: str(v.cotizacion_id) }
  },
  /** Estado autoritativo: inventario completo, acciones pendientes, grupos, traslado, versión. */
  async getSession(requestId: string): Promise<Session> { return parseSession(await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}/estado`)) },
  async updateTraslado(requestId: string, traslado: Traslado): Promise<Session> {
    return parseSession(await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}/traslado`, { method: 'PUT', body: JSON.stringify(buildTraslado(traslado)) }))
  },
  /** Una fotografía de un grupo (máx. 2 por grupo y 6 por cotización, lo hace cumplir el backend). Devuelve el cuerpo del análisis (incluye `simulado`). */
  async analyzePhoto(requestId: string, photo: File, groupId: string, key: string, actionId?: string): Promise<Json> {
    const body = new FormData(); body.append('grupo_id', groupId); if (actionId) body.append('accion_id', actionId); body.append('imagen', photo)
    return request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/analizar`, { method: 'POST', body, headers: actionHeaders(key) })
  },
  async respond(requestId: string, answer: Json, key: string): Promise<Session> {
    return parseSession(await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/responder`, { method: 'POST', body: JSON.stringify(answer), headers: actionHeaders(key) }))
  },
  async confirm(requestId: string, payload: Json, key: string): Promise<Session> {
    return parseSession(await request<Json>(`/ai/cotizaciones/${encodeURIComponent(requestId)}/confirmar`, { method: 'POST', body: JSON.stringify(payload), headers: actionHeaders(key) }))
  },
  /** Solo para cotizaciones `completed`: precio, vehículo, ayudantes, caso, PDF y seguimiento reales. */
  async getQuote(requestId: string) {
    const v = await request<Json>(`/cotizaciones/${encodeURIComponent(requestId)}`)
    if (v.estado !== 'completed' || !v.precio) throw new ApiError(str(v.motivo, `La cotización todavía está en estado «${str(v.estado, 'desconocido')}».`))
    return mapQuote(v, requestId)
  },
  async getCatalogItems(serviceType = 'mudanza'): Promise<CatalogItem[]> { return (await request<Json[]>(`/catalogo?tipo_servicio=${encodeURIComponent(serviceType)}`)).map(parseCatalogItem) },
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
