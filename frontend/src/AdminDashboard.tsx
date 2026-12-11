import { useEffect, useMemo, useState } from 'react'
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, Bell, Box, Boxes, CalendarDays, Check, ChevronDown, CircleDollarSign, Clock3, FileText, Home, Image, Layers3, LogOut, MoreHorizontal, PackageCheck, Search, Settings, ShieldCheck, Truck, Users, X, Zap } from 'lucide-react'
import { api, demoDashboard, type AdminDashboard, type AdminRequest } from './api'

type Section = 'Dashboard' | 'Cotizaciones' | 'Solicitudes' | 'Consumo de IA' | 'Catálogos' | 'Reportes' | 'Configuración'

const navItems: Array<{ label: Section; icon: typeof Home }> = [
  { label: 'Dashboard', icon: Home }, { label: 'Cotizaciones', icon: FileText },
  { label: 'Solicitudes', icon: PackageCheck }, { label: 'Consumo de IA', icon: Activity },
  { label: 'Catálogos', icon: Layers3 }, { label: 'Reportes', icon: BarChart3 }, { label: 'Configuración', icon: Settings },
]

function CostChart({ data }: { data: AdminDashboard['trend'] }) {
  const coords = data.map((point, index) => ({
    x: 35 + index * (530 / Math.max(1, data.length - 1)),
    y: 148 - (point.cost / 1.5) * 120,
  }))
  const line = coords.map((point) => `${point.x},${point.y}`).join(' ')
  const area = `35,148 ${line} 565,148`
  return <div className="chart-wrap">
    <div className="chart-legend"><span><i className="legend-line" />Costo de IA (USD)</span><span><i className="legend-bar" />Cotizaciones</span></div>
    <svg className="cost-chart" viewBox="0 0 600 190" role="img" aria-label="Costo de IA y cotizaciones por periodo">
      {[0, 1, 2, 3, 4].map((row) => <g key={row}><line x1="34" x2="568" y1={28 + row * 30} y2={28 + row * 30} className="chart-grid" /><text x="4" y={32 + row * 30} className="chart-label">{(1.5 - row * .375).toFixed(2)}</text></g>)}
      {coords.map((point, index) => <rect key={`bar-${index}`} x={point.x - 13} y={148 - data[index].quotes * 4.5} width="26" height={data[index].quotes * 4.5} rx="3" className="chart-column" />)}
      <polygon points={area} className="chart-area" />
      <polyline points={line} className="chart-line" />
      {coords.map((point, index) => <g key={`point-${index}`}><circle cx={point.x} cy={point.y} r="4" className="chart-point" /><text x={point.x} y="176" textAnchor="middle" className="chart-label">{data[index].label}</text></g>)}
    </svg>
  </div>
}

function DistributionChart({ distribution }: { distribution: AdminDashboard['distribution'] }) {
  const total = distribution.reduce((sum, item) => sum + item.amount, 0) || 1
  let cursor = 0
  const slices = distribution.map((item) => {
    const start = cursor
    cursor += item.amount / total * 100
    return `${item.color} ${start}% ${cursor}%`
  }).join(', ')
  return <div className="distribution-content"><div className="donut-chart" style={{ background: `conic-gradient(${slices})` }}><div><strong>${total.toFixed(2)}</strong><span>USD<br />Total</span></div></div><div className="distribution-legend">{distribution.map((item) => <div className="distribution-row" key={item.label}><span className="distribution-swatch" style={{ background: item.color }} /><span>{item.label}<small>${item.amount.toFixed(2)} ({Math.round(item.amount / total * 100)}%)</small></span></div>)}</div></div>
}

function RequestsTable({ rows, onSelect }: { rows: AdminRequest[]; onSelect: (row: AdminRequest) => void }) {
  return <div className="table-scroll"><table className="requests-table"><thead><tr><th>ID de cotización</th><th>Estado</th><th>Imágenes</th><th>Costo reportado / estimado</th><th>Vehículo recomendado</th><th>Precio estimado</th><th /></tr></thead><tbody>{rows.map((row) => <tr key={row.id}><td><button className="table-link" onClick={() => onSelect(row)}>{row.id}</button><small className="table-customer">{row.customer} · {row.createdAt}</small></td><td><span className={`status-chip ${row.status.toLowerCase().replace(' ', '-')}`}><i />{row.status}</span></td><td><Image size={14} /> {row.images}</td><td><small>Reportado: {row.aiCost === null ? 'Desconocido' : `US$ ${row.aiCost.toFixed(6)}`}<br />Estimado: {row.estimatedAiCost === null ? 'No disponible' : `US$ ${row.estimatedAiCost.toFixed(6)}`}</small></td><td><Truck size={15} /> {row.vehicle}</td><td>{row.priceRange}</td><td><button className="icon-button" onClick={() => onSelect(row)} aria-label={`Ver ${row.id}`}><MoreHorizontal size={17} /></button></td></tr>)}</tbody></table></div>
}

export default function AdminDashboard({ onExit }: { onExit: () => void }) {
  const [section, setSection] = useState<Section>('Dashboard')
  const [range, setRange] = useState('30d')
  const [dashboard, setDashboard] = useState<AdminDashboard>(demoDashboard)
  const [rows, setRows] = useState<AdminRequest[]>(demoDashboard.recent)
  const [selected, setSelected] = useState<AdminRequest | null>(null)
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState('Todos')
  const [adminSettings, setAdminSettings] = useState({ businessName: 'Cotiza Carga', currency: 'CRC', notificationsEnabled: true })
  const [settingsSaved, setSettingsSaved] = useState('')
  const [savingSettings, setSavingSettings] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let alive = true
    setLoading(true); setError('')
    Promise.all([api.getAdminDashboard(range), api.getAdminRequests()])
      .then(([summary, requests]) => { if (alive) { setDashboard(summary); setRows(requests) } })
      .catch((reason: unknown) => { if (alive) setError(reason instanceof Error ? reason.message : 'No se pudo cargar el panel.') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [range])

  const pending = useMemo(() => rows.filter((row) => row.status !== 'Completada'), [rows])
  const filteredRows = useMemo(() => {
    const source = section === 'Cotizaciones' ? rows.filter((row) => row.status === 'Completada') : rows
    return source.filter((row) => (statusFilter === 'Todos' || row.status === statusFilter) && `${row.id} ${row.customer}`.toLowerCase().includes(searchTerm.toLowerCase()))
  }, [rows, section, searchTerm, statusFilter])
  async function saveSettings() {
    setSavingSettings(true); setSettingsSaved(''); setError('')
    try { await api.updateAdminSettings(adminSettings); setSettingsSaved('Preferencias guardadas.') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'No se pudieron guardar las preferencias.') }
    finally { setSavingSettings(false) }
  }
  const sectionSubtitle: Record<Section, string> = {
    Dashboard: 'Gestión de cotizaciones, consumo de IA y operación del negocio',
    Cotizaciones: 'Historial de cotizaciones procesadas por Cotiza Carga',
    Solicitudes: 'Revisa las solicitudes pendientes y su estado actual',
    'Consumo de IA': 'Seguimiento de proveedores, modelos, tokens y costos',
    Catálogos: 'Administra vehículos, servicios y artículos del inventario',
    Reportes: 'Resumen operativo y financiero del periodo seleccionado',
    Configuración: 'Preferencias del negocio y del administrador',
  }

  return <div className="admin-app">
    <aside className="admin-sidebar">
      <button className="admin-brand" onClick={() => setSection('Dashboard')}><span className="admin-brand-icon"><Truck size={27} /></span><span>Cotiza <b>Carga</b><small>Mudanzas y Transporte Inteligente</small></span></button>
      <span className="sidebar-caption">GESTIÓN DEL NEGOCIO</span>
      <nav className="admin-nav">{navItems.map(({ label, icon: Icon }) => <button key={label} className={`admin-nav-item ${section === label ? 'selected' : ''}`} onClick={() => setSection(label)}><Icon size={18} /><span>{label}</span>{label === 'Solicitudes' && pending.length > 0 && <b className="pending-count">{pending.length}</b>}{label === 'Catálogos' && <ChevronDown size={14} className="nav-chevron" />}</button>)}</nav>
      <div className="sidebar-bottom"><div className="sidebar-truck-art"><Truck size={94} strokeWidth={1.2} /></div><div className="admin-user"><span className="user-avatar">AC</span><span><b>Admin Cotiza Carga</b><small>Administrador</small></span><ChevronDown size={15} /></div></div>
    </aside>

    <main className="admin-main">
      <header className="admin-topbar"><div className="admin-heading"><div className="admin-mobile-brand"><Truck size={21} /> Cotiza <b>Carga</b></div><h1>{section === 'Dashboard' ? 'Panel de Cotiza Carga' : section}</h1><p>{sectionSubtitle[section]}</p></div><div className="admin-top-actions"><label className="range-select"><CalendarDays size={15} /><select value={range} onChange={(event) => setRange(event.target.value)}><option value="7d">Últimos 7 días</option><option value="30d">Últimos 30 días</option><option value="90d">Últimos 90 días</option><option value="year">Este año</option></select><ChevronDown size={14} /></label><button className="icon-button notification-button" aria-label="Notificaciones"><Bell size={18} /><i /></button><button className="admin-account"><span className="user-avatar">AC</span><span>Admin Cotiza Carga</span><ChevronDown size={14} /></button><button className="admin-exit" onClick={onExit} title="Volver al cliente"><LogOut size={17} /></button></div></header>
      <div className="admin-content">
        {error && <div className="admin-error"><X size={16} />{error}</div>}
        {loading && <div className="loading-strip"><span /> Actualizando información...</div>}

        {section === 'Dashboard' && <>
          <section className="metric-grid">
            <Metric icon={<FileText />} title="Cotizaciones procesadas" value={dashboard.metrics.processed.toLocaleString('es-CR')} delta="+18%" comparison="vs. periodo anterior" tone="blue" />
            <Metric icon={<Image />} title="Fotografías analizadas" value={dashboard.metrics.photos.toLocaleString('es-CR')} delta="+22%" comparison="vs. periodo anterior" tone="sky" />
            <Metric icon={<Activity />} title="Consumo de IA (acumulado)" value={`$${(dashboard.metrics.aiCost === null ? 'Desconocido' : dashboard.metrics.aiCost.toFixed(6))} USD`} delta="−12%" comparison="vs. periodo anterior" tone="green" inverse />
            <Metric icon={<CircleDollarSign />} title="Costo promedio por cotización" value={`$${(dashboard.metrics.averageCost === null ? 'Desconocido' : dashboard.metrics.averageCost.toFixed(6))} USD`} delta="−25%" comparison="vs. periodo anterior" tone="orange" inverse />
            <Metric icon={<Clock3 />} title="Tiempo de respuesta promedio" value={`${dashboard.metrics.responseSeconds.toFixed(1)} s`} delta="−18%" comparison="vs. periodo anterior" tone="violet" inverse />
          </section>
          <section className="admin-grid-two">
            <Panel title="Consumo de IA en el tiempo" icon={<Activity size={17} />}><CostChart data={dashboard.trend} /></Panel>
            <Panel title="Consumo de IA (detalle del periodo)" icon={<Zap size={17} />}><div className="ai-detail-grid"><InfoCell icon={<Activity />} label="Proveedor IA" value={dashboard.ai.provider} /><InfoCell icon={<Layers3 />} label="Modelo usado" value={dashboard.ai.model} /><InfoCell icon={<ArrowDownRight />} label="Tokens de entrada" value={dashboard.ai.inputTokens.toLocaleString('en-US')} /><InfoCell icon={<ArrowUpRight />} label="Tokens de salida" value={dashboard.ai.outputTokens.toLocaleString('en-US')} /><InfoCell icon={<CircleDollarSign />} label="Costo reportado total" value={dashboard.ai.totalCost === null ? 'Desconocido' : `US$ ${dashboard.ai.totalCost.toFixed(6)}`} green /><InfoCell icon={<CircleDollarSign />} label="Costo estimado total" value={dashboard.ai.estimatedCost === null ? 'No disponible' : `US$ ${dashboard.ai.estimatedCost.toFixed(6)}`} /><InfoCell icon={<CircleDollarSign />} label="Intentos con costo desconocido" value={String(dashboard.ai.unknownCostCount)} /><InfoCell icon={<Clock3 />} label="Tiempo de respuesta promedio" value={`${dashboard.ai.responseSeconds.toFixed(1)} s`} /></div></Panel>
          </section>
          <section className="admin-grid-two lower-grid">
            <Panel title="Distribución del consumo de IA" icon={<Box size={17} />}><DistributionChart distribution={dashboard.distribution} /></Panel>
            <Panel title="Solicitudes recientes" icon={<FileText size={17} />} action={<button className="panel-link" onClick={() => setSection('Solicitudes')}>Ver todas las solicitudes <ArrowRight size={13} /></button>}><RequestsTable rows={dashboard.recent} onSelect={setSelected} /></Panel>
          </section>
        </>}

        {(section === 'Cotizaciones' || section === 'Solicitudes') && <section className="panel full-panel"><div className="panel-heading"><div><span className="panel-icon"><FileText size={17} /></span><h2>{section === 'Solicitudes' ? 'Solicitudes del negocio' : 'Cotizaciones recientes'}</h2></div><div className="table-tools"><label className="search-box"><Search size={15} /><input value={searchTerm} onChange={(event) => setSearchTerm(event.target.value)} placeholder="Buscar por ID o cliente" /></label><label className="filter-select"><span>Estado</span><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option>Todos</option><option>Completada</option><option>Pendiente</option><option>En revisión</option></select><ChevronDown size={13} /></label></div></div><RequestsTable rows={filteredRows} onSelect={setSelected} /></section>}

        {section === 'Consumo de IA' && <>
          <section className="metric-grid ai-metrics"><Metric icon={<CircleDollarSign />} title="Costo de IA acumulado" value={`$${(dashboard.ai.totalCost === null ? 'Desconocido' : dashboard.ai.totalCost.toFixed(6))} USD`} delta="−12%" comparison="vs. periodo anterior" tone="green" inverse /><Metric icon={<ArrowDownRight />} title="Tokens de entrada" value={dashboard.ai.inputTokens.toLocaleString('en-US')} delta="+14%" comparison="vs. periodo anterior" tone="blue" /><Metric icon={<ArrowUpRight />} title="Tokens de salida" value={dashboard.ai.outputTokens.toLocaleString('en-US')} delta="+8%" comparison="vs. periodo anterior" tone="sky" /><Metric icon={<Clock3 />} title="Tiempo de respuesta" value={`${dashboard.ai.responseSeconds.toFixed(1)} s`} delta="−18%" comparison="vs. periodo anterior" tone="violet" inverse /></section>
          <section className="admin-grid-two"><Panel title="Consumo de IA en el tiempo" icon={<Activity size={17} />}><CostChart data={dashboard.trend} /></Panel><Panel title="Distribución por tipo de procesamiento" icon={<Zap size={17} />}><DistributionChart distribution={dashboard.distribution} /></Panel></section>
          <Panel title="Configuración activa del proveedor" icon={<ShieldCheck size={17} />}><div className="provider-summary"><InfoCell icon={<Activity />} label="Proveedor IA" value={dashboard.ai.provider} /><InfoCell icon={<Layers3 />} label="Modelo usado" value={dashboard.ai.model} /><InfoCell icon={<Image />} label="Imágenes procesadas" value={String(dashboard.metrics.photos)} /><InfoCell icon={<CircleDollarSign />} label="Costo promedio por solicitud" value={`$${(dashboard.metrics.averageCost === null ? 'Desconocido' : dashboard.metrics.averageCost.toFixed(6))} USD`} /></div></Panel>
        </>}

        {section === 'Catálogos' && <div className="catalog-grid"><CatalogCard icon={<Truck />} title="Vehículos" count="4 vehículos activos" rows={['Panel (1.5 t) · hasta 6 m³', 'Camión 3.5 t · hasta 14 m³', 'Camión mediano · hasta 16 m³', 'Camión 8 t · hasta 30 m³']} /><CatalogCard icon={<Users />} title="Servicios y ayudantes" count="3 tipos de servicio" rows={['Mudanza', 'Transporte de carga', 'Traslado de oficina']} /><CatalogCard icon={<Boxes />} title="Artículos del inventario" count="Catálogo de referencia" rows={['Muebles y electrodomésticos', 'Cajas por categoría', 'Volumen y peso estimados']} /></div>}

        {section === 'Reportes' && <div className="report-layout"><Panel title="Resumen del periodo" icon={<BarChart3 size={17} />}><div className="report-stats"><InfoCell icon={<FileText />} label="Cotizaciones procesadas" value={String(dashboard.metrics.processed)} /><InfoCell icon={<CircleDollarSign />} label="Costo total de IA" value={`$${(dashboard.metrics.aiCost === null ? 'Desconocido' : dashboard.metrics.aiCost.toFixed(6))} USD`} /><InfoCell icon={<Image />} label="Imágenes analizadas" value={String(dashboard.metrics.photos)} /><InfoCell icon={<Clock3 />} label="Respuesta promedio" value={`${dashboard.metrics.responseSeconds.toFixed(1)} s`} /></div></Panel><Panel title="Tendencia de consumo" icon={<Activity size={17} />}><CostChart data={dashboard.trend} /></Panel><Panel title="Costos por categoría" icon={<CircleDollarSign size={17} />}><DistributionChart distribution={dashboard.distribution} /></Panel></div>}

        {section === 'Configuración' && <section className="panel settings-panel"><div className="settings-heading"><span className="settings-icon"><Settings size={22} /></span><div><h2>Configuración del negocio</h2><p>Preferencias de Cotiza Carga y del panel administrativo.</p></div></div><div className="settings-row"><div><b>Nombre del negocio</b><small>Nombre visible en cotizaciones y reportes</small></div><input value={adminSettings.businessName} onChange={(event) => setAdminSettings((current) => ({ ...current, businessName: event.target.value }))} /></div><div className="settings-row"><div><b>Moneda de cotización</b><small>Moneda usada para mostrar precios</small></div><select value={adminSettings.currency} onChange={(event) => setAdminSettings((current) => ({ ...current, currency: event.target.value }))}><option value="CRC">Colón costarricense (₡)</option><option value="USD">Dólar estadounidense ($)</option></select></div><div className="settings-row"><div><b>Notificaciones de solicitudes</b><small>Mostrar alertas para solicitudes nuevas</small></div><button className={`toggle-on ${adminSettings.notificationsEnabled ? '' : 'off'}`} aria-label={adminSettings.notificationsEnabled ? 'Desactivar notificaciones' : 'Activar notificaciones'} aria-pressed={adminSettings.notificationsEnabled} onClick={() => setAdminSettings((current) => ({ ...current, notificationsEnabled: !current.notificationsEnabled }))}><span /></button></div>{settingsSaved && <div className="success-banner"><Check size={15} />{settingsSaved}</div>}<button className="button button-primary settings-save" onClick={saveSettings} disabled={savingSettings || !adminSettings.businessName.trim()}><Check size={16} /> {savingSettings ? 'Guardando…' : 'Guardar preferencias'}</button></section>}
      </div>
      <footer className="admin-footer"><span>© 2026 Cotiza Carga · Panel del negocio</span><span className={`admin-mode ${api.mode}`}>{api.mode === 'mock' ? 'Datos de demostración' : 'Conectado al backend'}</span></footer>
    </main>

    {selected && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelected(null) }}><section className="request-modal" role="dialog" aria-modal="true" aria-labelledby="request-modal-title"><button className="modal-close" onClick={() => setSelected(null)} aria-label="Cerrar"><X size={18} /></button><span className="section-kicker">DETALLE DE SOLICITUD</span><h2 id="request-modal-title">{selected.id}</h2><p>{selected.customer} · {selected.createdAt}</p><div className="modal-data"><InfoCell icon={<PackageCheck />} label="Estado" value={selected.status} /><InfoCell icon={<Image />} label="Imágenes analizadas" value={String(selected.images)} /><InfoCell icon={<Truck />} label="Vehículo recomendado" value={selected.vehicle} /><InfoCell icon={<CircleDollarSign />} label="Rango estimado" value={selected.priceRange} /><InfoCell icon={<Activity />} label="Costo de IA" value={`$${(selected.aiCost === null ? 'Desconocido' : selected.aiCost.toFixed(6))} USD`} /></div><button className="button button-secondary modal-done" onClick={() => setSelected(null)}>Cerrar detalle</button></section></div>}
  </div>
}

function Metric({ icon, title, value, delta, comparison, tone, inverse = false }: { icon: React.ReactNode; title: string; value: string; delta: string; comparison: string; tone: string; inverse?: boolean }) {
  return <article className={`metric-card tone-${tone}`}><div className="metric-head"><span className="metric-icon">{icon}</span><span className="metric-title">{title}</span></div><strong className="metric-value">{value}</strong><span className={`metric-delta ${inverse ? 'good-down' : 'good-up'}`}><ArrowUpRight size={13} /> {delta} <small>{comparison}</small></span></article>
}

function Panel({ title, icon, action, children }: { title: string; icon: React.ReactNode; action?: React.ReactNode; children: React.ReactNode }) {
  return <section className="panel"><div className="panel-heading"><div><span className="panel-icon">{icon}</span><h2>{title}</h2></div>{action}</div>{children}</section>
}

function InfoCell({ icon, label, value, green = false }: { icon: React.ReactNode; label: string; value: string; green?: boolean }) {
  return <div className={`info-cell ${green ? 'is-green' : ''}`}><span className="info-cell-icon">{icon}</span><span><small>{label}</small><b>{value}</b></span></div>
}

function CatalogCard({ icon, title, count, rows }: { icon: React.ReactNode; title: string; count: string; rows: string[] }) {
  return <section className="panel catalog-card"><div className="catalog-head"><span className="catalog-icon">{icon}</span><div><h2>{title}</h2><small>{count}</small></div><button className="icon-button" aria-label={`Opciones de ${title}`}><MoreHorizontal size={17} /></button></div><ul>{rows.map((row) => <li key={row}>{row}<ChevronDown size={14} /></li>)}</ul><button className="panel-link catalog-edit">Administrar catálogo <ArrowRight size={13} /></button></section>
}
