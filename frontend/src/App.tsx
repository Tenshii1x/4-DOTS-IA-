import { useEffect, useState, type FormEvent } from 'react'
import { ArrowLeft, ArrowRight, Camera, Check, CheckCircle2, ChevronDown, CircleHelp, ClipboardList, ImagePlus, Minus, Package, Plus, Sparkles, Truck, Weight, X } from 'lucide-react'
import AdminDashboard from './AdminDashboard'
import { api, ApiError, type InventoryItem, type Quote } from './api'

const stepLabels = ['Solicitud', 'Evidencia', 'Análisis IA', 'Cotización']
type ClarificationKind = 'photo' | 'description' | 'weight' | 'unknown'

type ServiceOption = { codigo: string; nombre: string }
type EvidenceArea = { id: string; name: string; photos: File[] }

export default function App() {
  const [showAdmin, setShowAdmin] = useState(false)
  const [showAdminAccess, setShowAdminAccess] = useState(false)
  const [panelToken, setPanelToken] = useState('')
  const [panelAccessError, setPanelAccessError] = useState('')
  const [panelAccessBusy, setPanelAccessBusy] = useState(false)
  const [connectionStatus, setConnectionStatus] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [agentStatus, setAgentStatus] = useState<'unchecked' | 'available' | 'missing_route' | 'unavailable'>('unchecked')
  const [step, setStep] = useState(1)
  const [service, setService] = useState('')
  const [origin, setOrigin] = useState('')
  const [destination, setDestination] = useState('')
  const [areas, setAreas] = useState<EvidenceArea[]>([{ id: 'area-1', name: 'Sala', photos: [] }])
  const [extraPhotos, setExtraPhotos] = useState<File[]>([])
  const [areaPhotoUrls, setAreaPhotoUrls] = useState<Record<string, string[]>>({})
  const [extraPhotoUrls, setExtraPhotoUrls] = useState<string[]>([])
  const [inventory, setInventory] = useState<InventoryItem[]>([])
  const [quote, setQuote] = useState<Quote | null>(null)
  const [requestId, setRequestId] = useState('')
  const [clarification, setClarification] = useState<ClarificationKind>('unknown')
  const [description, setDescription] = useState('')
  const [approxWeight, setApproxWeight] = useState('')
  const [newItemId, setNewItemId] = useState('')
  const [services, setServices] = useState<ServiceOption[]>([])
  const [catalog, setCatalog] = useState<InventoryItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  useEffect(() => {
    const next = Object.fromEntries(areas.map((area) => [area.id, area.photos.map((file) => URL.createObjectURL(file))]))
    setAreaPhotoUrls(next)
    return () => Object.values(next).flat().forEach((url) => URL.revokeObjectURL(url))
  }, [areas])
  useEffect(() => {
    const urls = extraPhotos.map((file) => URL.createObjectURL(file))
    setExtraPhotoUrls(urls)
    return () => urls.forEach((url) => URL.revokeObjectURL(url))
  }, [extraPhotos])
  useEffect(() => {
    let alive = true
    Promise.all([api.getServices(), api.getCatalog()]).then(([serviceRows, items]) => {
      if (!alive) return
      setConnectionStatus('connected')
      const available = serviceRows as ServiceOption[]
      setServices(available); setService(available[0]?.codigo ?? '')
      setCatalog(items); setNewItemId(items[0]?.id ?? '')
    }).catch((reason) => { if (alive) { setConnectionStatus('offline'); setError(messageOf(reason, 'No se pudieron cargar los servicios y el catálogo.')) } })
    return () => { alive = false }
  }, [])

  const estimatedVolume = inventory.reduce((sum, item) => sum + (item.unitVolumeM3 || 0) * item.quantity, 0)
  const estimatedWeight = inventory.reduce((sum, item) => sum + (item.unitWeightKg || 0) * item.quantity, 0)
  const statusText = connectionStatus === 'checking' ? 'Conectando API'
    : connectionStatus === 'offline' ? 'API sin conexión'
      : agentStatus === 'unchecked' ? 'Servicios conectados · agente sin probar'
        : agentStatus === 'available' ? 'Ruta del agente responde'
          : agentStatus === 'missing_route' ? 'Falta la ruta del agente en API'
            : 'Agente IA sin configuración'

  async function startRequest() {
    setBusy(true); setError(''); setSuccess('')
    try {
      const result = await api.createRequest({ serviceType: service, origin, destination })
      setRequestId(result.id); setStep(2)
    } catch (reason) { setError(messageOf(reason, 'No se pudo iniciar la solicitud.')) }
    finally { setBusy(false) }
  }

  async function analyzePhotos() {
    if (!areas.some((area) => area.photos.length)) { setError('Agrega al menos una foto a un área para continuar.'); return }
    setBusy(true); setError(''); setStep(3)
    try {
      const detected: InventoryItem[] = []
      for (const area of areas) {
        const zone = area.name.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '') || 'area'
        for (const [index, photo] of area.photos.entries()) {
          const result = await api.analyzePhotos(requestId, [photo], area.name, `${zone}-${area.id}-${index + 1}`)
          setAgentStatus('available')
          detected.push(...result.inventory)
        }
      }
      if (!detected.length) throw new Error('El backend no devolvió objetos para esta evidencia.')
      setInventory(detected)
      setStep(detected.some((item) => item.needsClarification || item.requiresManualReview) ? 4 : 7)
    } catch (reason) { updateAgentStatusFromFailure(reason); setError(messageOf(reason, 'No se pudieron analizar las fotos.')); if (!('outcomeUnknown' in (reason as object)) || !(reason as { outcomeUnknown?: boolean }).outcomeUnknown) setStep(2) }
    finally { setBusy(false) }
  }

  async function submitMoreInfo() {
    if (clarification === 'photo' && !extraPhotos.length) { setError('Agrega una foto del contenido de las cajas.'); return }
    if (clarification === 'photo' && extraPhotos.length > 1) { setError('El contrato actual admite una foto por aclaración. Quita las fotos adicionales y envía una por vez.'); return }
    if (clarification === 'description' && !description.trim()) { setError('Describe brevemente qué hay en las cajas.'); return }
    if (clarification === 'weight' && (!approxWeight || Number(approxWeight) <= 0)) { setError('Indica un peso aproximado mayor que cero.'); return }
    setBusy(true); setError('')
    try {
      const result = await api.submitClarification(requestId, {
        kind: clarification,
        actionId: inventory.find((item) => item.needsClarification)?.actionId ?? '',
        groupId: inventory.find((item) => item.needsClarification)?.groupId,
        description: description.trim() || undefined,
        approximateWeightKg: approxWeight ? Number(approxWeight) : undefined,
        photos: extraPhotos,
      })
      if (clarification === 'photo' || clarification === 'description' || clarification === 'weight' || clarification === 'unknown') setAgentStatus('available')
      setInventory(result.inventory); setStep(result.inventory.some((item) => item.needsClarification || item.requiresManualReview) ? 4 : 7)
    } catch (reason) { updateAgentStatusFromFailure(reason); setError(messageOf(reason, 'No se pudo actualizar la información.')) }
    finally { setBusy(false) }
  }

  async function confirmInventory() {
    setBusy(true); setError('')
    try {
      const updated = await api.updateInventory(requestId, inventory)
      const finalInventory = updated.inventory || inventory
      setInventory(finalInventory)
      setQuote(await api.getQuote(requestId)); setStep(8)
    } catch (reason) { updateAgentStatusFromFailure(reason); setError(messageOf(reason, 'No se pudo generar la cotización.')) }
    finally { setBusy(false) }
  }

  function pickFiles(files: FileList | null, extra = false) {
    if (!files) return
    const chosen = Array.from(files).filter((file) => file.type.startsWith('image/'))
    if (!chosen.length) { setError('Selecciona archivos de imagen.'); return }
    if (extra) {
      setExtraPhotos([chosen[0]])
      if (chosen.length > 1) setError('Por ahora solo se puede enviar una foto de aclaración por solicitud. Se conservó la primera.')
      else setError('')
      return
    }
    setError('')
  }

  function updateAgentStatusFromFailure(reason: unknown) {
    if (!(reason instanceof ApiError)) return
    if (reason.status === 404 && reason.message.startsWith('El backend todavía no publica')) setAgentStatus('missing_route')
    else if (reason.status === 404) return
    else if (reason.status === undefined || reason.status >= 500) setAgentStatus('unavailable')
    else setAgentStatus('available')
  }

  function addArea() { setAreas((current) => [...current, { id: `area-${crypto.randomUUID().slice(0, 8)}`, name: 'Otra área', photos: [] }]) }
  function updateArea(id: string, update: Partial<EvidenceArea>) { setAreas((current) => current.map((area) => area.id === id ? { ...area, ...update } : area)) }
  function addAreaPhotos(id: string, files: FileList | null) {
    const selected = Array.from(files ?? []).filter((file) => file.type.startsWith('image/'))
    if (!selected.length) { setError('Selecciona archivos de imagen.'); return }
    setAreas((current) => current.map((area) => area.id === id ? { ...area, photos: [...area.photos, ...selected] } : area))
    setError('')
  }

  function changeQuantity(id: string, amount: number) {
    setInventory((current) => current.map((item) => item.id === id ? { ...item, quantity: Math.max(1, item.quantity + amount) } : item))
  }

  function removeItem(id: string) { setInventory((current) => current.filter((item) => item.id !== id)) }

  function addInventoryItem() {
    const candidate = catalog.find((item) => item.id === newItemId)
    if (!candidate) return
    setInventory((current) => {
      const exists = current.find((item) => item.id === candidate.id)
      return exists ? current.map((item) => item.id === candidate.id ? { ...item, quantity: item.quantity + 1 } : item) : [...current, { ...candidate }]
    })
  }

  async function downloadPdf() {
    if (!quote) return
    setError('')
    try {
      const pdf = await api.downloadQuotePdf(requestId)
      const url = URL.createObjectURL(pdf)
      const link = document.createElement('a'); link.href = url; link.download = `${quote.id}.pdf`; link.click()
      URL.revokeObjectURL(url)
    } catch (reason) { setError(messageOf(reason, 'No se pudo descargar el PDF.')) }
  }

  async function requestService() {
    setBusy(true); setError(''); setSuccess('')
    try {
      const result = await api.requestService(requestId)
      setSuccess(`Solicitud enviada correctamente. Referencia: ${result.reference}`)
    } catch (reason) { setError(messageOf(reason, 'No se pudo enviar la solicitud de servicio.')) }
    finally { setBusy(false) }
  }

  function reset() {
    setStep(1); setAreas([{ id: 'area-1', name: 'Sala', photos: [] }]); setExtraPhotos([]); setInventory([]); setQuote(null); setRequestId('')
    setDescription(''); setApproxWeight(''); setError(''); setSuccess('')
  }

  function openAdmin() {
    const token = sessionStorage.getItem('cotiza-panel-token')
    setPanelToken(token ?? ''); setPanelAccessError(''); setShowAdminAccess(true)
  }

  async function enterAdmin(token: string) {
    setPanelAccessBusy(true); setPanelAccessError('')
    try { await api.verifyPanelToken(token); setShowAdminAccess(false); setShowAdmin(true) }
    catch (reason) {
      const status = (reason as { status?: number })?.status
      setPanelAccessError(status === 503
        ? 'El panel no está habilitado en el backend. El responsable debe configurar PANEL_TOKEN y reiniciar la API.'
        : status === 401 || status === 403
          ? 'El token no fue aceptado. Verifica la clave del panel con quien administra el backend.'
          : messageOf(reason, 'No se pudo validar el acceso al panel.'))
    } finally { setPanelAccessBusy(false) }
  }

  function submitPanelAccess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (panelToken.trim()) void enterAdmin(panelToken.trim())
  }

  if (showAdmin) return <AdminDashboard onExit={() => setShowAdmin(false)} />

  return <div className="app-shell customer-app">
    <header className="topbar">
      <a className="brand" href="#inicio" onClick={(event) => { event.preventDefault(); reset() }} aria-label="Cotiza Carga, inicio">
        <span className="brand-mark"><Truck size={25} strokeWidth={2.4} /></span>
        <span>Cotiza <b>Carga</b><small>Mudanzas y Transporte Inteligente</small></span>
      </a>
      <div className="topbar-right"><span className={`demo-pill ${connectionStatus === 'connected' && agentStatus === 'available' ? 'connected' : ''}`} role="status" aria-live="polite" title={statusText}><span />{statusText}</span><button className="admin-entry" onClick={openAdmin}><ClipboardList size={16} /><span>Panel del negocio</span></button></div>
    </header>

    <main className="main-layout customer-layout">
      <section className="workspace">
        <div className="eyebrow"><span className="eyebrow-icon"><Sparkles size={15} /></span> COTIZACIÓN INTELIGENTE</div>
        <h1>{titleForStep(step)}</h1>
        <p className="lead">{subtitleForStep(step)}</p>
        <nav className="stepper" aria-label="Progreso de cotización">{stepLabels.map((label, index) => { const progressStep = Math.min(step, 4); return <div className={`stepper-item ${progressStep === index + 1 ? 'active' : ''} ${progressStep > index + 1 ? 'done' : ''}`} key={label}><span className="step-number">{progressStep > index + 1 ? <Check size={14} /> : index + 1}</span><span>{label}</span></div> })}</nav>

        {error && <div className="error-banner" role="alert"><X size={17} />{error}</div>}
        {success && <div className="success-banner" role="status"><CheckCircle2 size={17} />{success}</div>}

        {step === 1 && <section className="form-card">
          <CardHeading kicker="INICIO DE SOLICITUD" title="Cotiza tu mudanza" icon={<Truck size={20} />} />
          <label className="field-label" htmlFor="service">Tipo de servicio</label>
          <div className="select-wrap"><Truck size={17} /><select id="service" value={service} onChange={(event) => { setService(event.target.value); api.getCatalog(event.target.value).then((items) => { setCatalog(items); setNewItemId(items[0]?.id ?? '') }).catch((reason) => setError(messageOf(reason, 'No se pudo cargar el catálogo del servicio.'))) }} disabled={!services.length}><option value="">{services.length ? 'Selecciona un servicio' : 'Cargando servicios…'}</option>{services.map((item) => <option key={item.codigo} value={item.codigo}>{item.nombre}</option>)}</select><ChevronDown size={16} /></div>
          <div className="field-grid"><div><label className="field-label" htmlFor="origin">Origen</label><input id="origin" value={origin} onChange={(event) => setOrigin(event.target.value)} placeholder="San José, CR" /></div><div><label className="field-label" htmlFor="destination">Destino</label><input id="destination" value={destination} onChange={(event) => setDestination(event.target.value)} placeholder="Heredia, CR" /></div></div>
          <div className="hint-box"><Sparkles size={18} /><span>La IA analizará tus fotos para identificar los objetos y estimar el espacio necesario.</span></div>
          <button className="button button-primary button-full" onClick={startRequest} disabled={busy || !service || !origin.trim() || !destination.trim()}>{busy ? 'Preparando solicitud…' : 'Comenzar'}<ArrowRight size={18} /></button>
        </section>}

        {step === 2 && <section className="form-card">
          <BackButton onClick={() => setStep(1)} /><CardHeading kicker="PASO 2 · CAPTURA DE EVIDENCIA" title="Toma fotos de tus espacios" subtitle="Incluye los muebles, las cajas y los objetos que vas a trasladar." icon={<ImagePlus size={20} />} />
          <div className="inventory-list">{areas.map((evidenceArea, areaIndex) => <section className="inventory-row evidence-area" key={evidenceArea.id}>
            <div className="evidence-area-head"><div><b>Área {areaIndex + 1}</b><small>Agrega una o varias fotos de esta habitación.</small></div>{areas.length > 1 && <button className="icon-button" type="button" aria-label={`Quitar área ${areaIndex + 1}`} onClick={() => setAreas((current) => current.filter((area) => area.id !== evidenceArea.id))}><X size={16} /></button>}</div>
            <label className="field-label" htmlFor={`room-${evidenceArea.id}`}>Habitación / área</label>
            <select id={`room-${evidenceArea.id}`} value={evidenceArea.name} onChange={(event) => updateArea(evidenceArea.id, { name: event.target.value })}><option>Sala</option><option>Cocina</option><option>Habitación</option><option>Baño</option><option>Oficina</option><option>Bodega</option><option>Otra área</option></select>
            <div className="photo-actions"><label className="photo-action"><input type="file" accept="image/*" capture="environment" multiple onChange={(event) => { addAreaPhotos(evidenceArea.id, event.target.files); event.currentTarget.value = '' }} /><span><Camera size={21} /></span><b>Tomar foto</b><small>Abre la cámara</small></label><label className="photo-action"><input type="file" accept="image/*" multiple onChange={(event) => { addAreaPhotos(evidenceArea.id, event.target.files); event.currentTarget.value = '' }} /><span><ImagePlus size={21} /></span><b>Galería</b><small>Elige imágenes</small></label></div>
            {(areaPhotoUrls[evidenceArea.id]?.length ?? 0) > 0 && <PhotoStrip files={evidenceArea.photos} urls={areaPhotoUrls[evidenceArea.id]} onRemove={(index) => updateArea(evidenceArea.id, { photos: evidenceArea.photos.filter((_, itemIndex) => itemIndex !== index) })} />}
          </section>)}</div>
          <button className="button button-secondary button-full" type="button" onClick={addArea}><Plus size={17} />Agregar otra habitación o área</button>
          <button className="button button-primary button-full" onClick={analyzePhotos} disabled={busy}>{busy ? 'Analizando imágenes…' : 'Analizar imágenes'}<Sparkles size={17} /></button>
        </section>}

        {step === 3 && <section className="form-card analysis-card"><span className="analysis-orbit"><span><Sparkles size={47} /></span></span><span className="section-kicker">PASO 3 · ANÁLISIS CON IA</span><h2>{busy ? 'Analizando tus objetos con inteligencia artificial' : 'No recibimos la confirmación del análisis'}</h2><p>{busy ? 'Identificamos los objetos, contamos cantidades y estimamos volumen y peso.' : 'Puedes reintentar esta misma acción. El identificador estable permite al backend reconocer el reintento.'}</p>{busy && <><div className="analysis-progress"><span /></div><div className="analysis-checks"><span><CheckCircle2 size={17} /> Detectando objetos...</span><span><CheckCircle2 size={17} /> Contando cantidades...</span><span><CheckCircle2 size={17} /> Estimando volumen y peso...</span><span className="analysis-current"><span className="spinner" /> Verificando información...</span></div></>}<span className="analysis-mode">Procesando con el proveedor configurado en backend</span>{!busy && <button className="button button-primary button-full" onClick={analyzePhotos}>Reintentar análisis<ArrowRight size={18} /></button>}</section>}

        {step === 4 && <section className="form-card">
          <BackButton onClick={() => setStep(2)} /><CardHeading kicker="PASO 4 · INVENTARIO DETECTADO" title="Estos son los objetos que identificamos" subtitle="Revisa el inventario preliminar antes de continuar." icon={<Package size={20} />} />
          <div className="inventory-list">{inventory.map((item) => <InventoryRow key={item.id} item={item} />)}</div>
          {inventory.some((item) => item.needsClarification) && <div className="uncertainty-box"><span className="uncertainty-icon">!</span><div><b>Necesitamos más información</b><p>Detectamos {inventory.find((item) => item.needsClarification)?.quantity ?? 1} cajas cerradas. Ayúdanos a estimar su peso y contenido.</p></div></div>}
          <button className="button button-primary button-full" onClick={() => setStep(inventory.some((item) => item.needsClarification || item.requiresManualReview) ? 5 : 7)}>Continuar<ArrowRight size={18} /></button>
        </section>}

        {step === 5 && <section className="form-card">
          <BackButton onClick={() => setStep(4)} /><CardHeading kicker="PASO 5 · INFORMACIÓN ADICIONAL" title="Necesitamos más información" subtitle="Detectamos cajas cerradas. Para estimar correctamente el peso y recomendar el vehículo adecuado, cuéntanos qué hay dentro." icon={<CircleHelp size={22} />} />
          <div className="uncertainty-box large"><span className="uncertainty-icon">!</span><div><b>Detectamos cajas cerradas</b><p>Sin conocer el contenido, el peso y la cotización pueden variar.</p></div></div>
          <p className="field-label choice-title">¿Cómo quieres brindarnos la información?</p>
          <div className="choice-list">
            <Choice active={clarification === 'photo'} icon={<Camera />} title="Tomar otra foto" description="Muestra el contenido de las cajas" onClick={() => setClarification('photo')} />
            <Choice active={clarification === 'description'} icon={<ClipboardList />} title="Describir contenido" description="Cuéntanos qué artículos hay" onClick={() => setClarification('description')} />
            <Choice active={clarification === 'weight'} icon={<Weight />} title="Indicar peso aproximado" description="Agrega un estimado en kilogramos" onClick={() => setClarification('weight')} />
            <Choice active={clarification === 'unknown'} icon={<CircleHelp />} title="No lo sé" description="Continuar con una estimación general" onClick={() => setClarification('unknown')} />
          </div>
          <button className="button button-primary button-full" onClick={() => { setError(''); setStep(6) }}>Continuar<ArrowRight size={18} /></button>
        </section>}

        {step === 6 && <section className="form-card">
          <BackButton onClick={() => setStep(5)} /><CardHeading kicker="PASO 6 · SEGUNDA EVIDENCIA" title={clarification === 'photo' ? 'Agrega una foto del contenido' : clarification === 'description' ? 'Describe el contenido de las cajas' : clarification === 'weight' ? 'Indica un peso aproximado' : 'Continuar sin más detalles'} subtitle="Esta información ayuda a actualizar el inventario y la estimación." icon={<ImagePlus size={20} />} />
          {clarification === 'photo' && <><p className="muted">Puedes agregar varias fotos en las áreas iniciales. Para esta aclaración, el contrato de la API admite una foto por solicitud.</p><div className="photo-actions"><label className="photo-action"><input type="file" accept="image/*" capture="environment" onChange={(event) => { pickFiles(event.target.files, true); event.currentTarget.value = '' }} /><span><Camera size={21} /></span><b>Tomar otra foto</b><small>Abre la cámara</small></label><label className="photo-action"><input type="file" accept="image/*" onChange={(event) => { pickFiles(event.target.files, true); event.currentTarget.value = '' }} /><span><ImagePlus size={21} /></span><b>Galería</b><small>Elige una imagen</small></label></div>{extraPhotoUrls.length > 0 && <PhotoStrip files={extraPhotos} urls={extraPhotoUrls} onRemove={(index) => setExtraPhotos((current) => current.filter((_, itemIndex) => itemIndex !== index))} />}</>}
          {clarification === 'description' && <><label className="field-label" htmlFor="description">Descripción del contenido</label><textarea id="description" rows={5} maxLength={300} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Ej. 2 cajas con ropa, 2 cajas con libros y 1 con utensilios de cocina…" /><div className="character-count">{description.length}/300</div></>}
          {clarification === 'weight' && <div className="weight-entry"><label className="field-label" htmlFor="weight">Peso aproximado de las cajas</label><div><input id="weight" type="number" min="1" max="10000" value={approxWeight} onChange={(event) => setApproxWeight(event.target.value)} placeholder="Ej. 80" /><span>kg</span></div><p>Si no tienes una cifra exacta, usa tu mejor estimación.</p></div>}
          {clarification === 'unknown' && <div className="unknown-note"><CircleHelp size={20} /><span>Usaremos una estimación general y podrás revisar el inventario antes de cotizar.</span></div>}
          <button className="button button-primary button-full" onClick={submitMoreInfo} disabled={busy}>{busy ? 'Actualizando inventario…' : 'Actualizar inventario'}<ArrowRight size={18} /></button>
        </section>}

        {step === 7 && <section className="form-card">
          <BackButton onClick={() => setStep(inventory.some((item) => item.needsClarification) ? 6 : 4)} /><CardHeading kicker="PASO 7 · INVENTARIO CONFIRMADO" title="Confirma tu inventario" subtitle="Puedes cambiar las cantidades o agregar otros artículos." icon={<Package size={20} />} />
          <div className="inventory-list editable-inventory">{inventory.map((item) => <div className="inventory-row" key={item.id}><span className="inventory-emoji">{item.icon}</span><span className="inventory-name">{item.name}{item.confidence != null && <small>{item.confidence}% confianza</small>}</span><div className="qty-control"><button onClick={() => changeQuantity(item.id, -1)} aria-label={`Quitar ${item.name}`}><Minus size={14} /></button><span>{item.quantity}</span><button onClick={() => changeQuantity(item.id, 1)} aria-label={`Agregar ${item.name}`}><Plus size={14} /></button></div><button className="remove-item" aria-label={`Eliminar ${item.name}`} onClick={() => removeItem(item.id)}><X size={14} /></button></div>)}</div>
          <div className="add-item-row"><select value={newItemId} onChange={(event) => setNewItemId(event.target.value)} aria-label="Artículo para agregar" disabled={!catalog.length}><option value="">{catalog.length ? 'Selecciona un artículo' : 'No hay artículos en el catálogo'}</option>{catalog.map((item) => <option key={item.id} value={item.id}>{item.icon} {item.name}</option>)}</select><button className="button button-secondary" onClick={addInventoryItem} disabled={!newItemId}><Plus size={15} /> Agregar artículo</button></div>
          <div className="estimate-grid"><div><Package size={19} /><span>Volumen estimado</span><b>{estimatedVolume.toFixed(1)} m³</b></div><div><Weight size={19} /><span>Peso estimado</span><b>{estimatedWeight.toLocaleString('es-CR')} kg</b></div></div>
          <div className="hint-box hint-green"><CheckCircle2 size={18} /><span>El inventario confirmado se usará para calcular la recomendación de transporte.</span></div>
          <button className="button button-primary button-full" onClick={confirmInventory} disabled={busy || inventory.length === 0}>{busy ? 'Calculando cotización…' : 'Confirmar inventario'}<Check size={17} /></button>
        </section>}

        {step === 8 && quote && <section className="form-card quote-card">
          <div className="quote-success"><span className="success-icon"><CheckCircle2 size={28} /></span><div><span className="section-kicker">COTIZACIÓN {quote.id}</span><h2>Tu cotización está lista</h2><p className="muted">Inventario confirmado · {quote.createdAt || 'Ahora'}</p></div></div>
          <div className="quote-inventory"><div className="quote-block-heading"><Package size={17} /><b>Inventario confirmado</b></div>{(quote.inventory || inventory).map((item) => <div className="quote-item" key={item.id}><span>{item.icon} {item.name}</span><b>× {item.quantity}</b></div>)}</div>
          <div className="quote-stats"><div><Package size={19} /><span>Volumen total estimado</span><strong>{quote.volumeM3} m³</strong></div><div><Weight size={19} /><span>Peso total estimado</span><strong>{quote.weightKg.toLocaleString('es-CR')} kg</strong></div></div>
          <div className="vehicle-card"><span className="vehicle-icon"><Truck size={28} /></span><div><span>Vehículo recomendado</span><strong>{quote.vehicle}</strong><small>Capacidad aproximada {quote.vehicleCapacityM3 ?? 16} m³</small></div><span className="vehicle-badge">Recomendado</span></div>
          <div className="quote-summary-grid"><div><span>Ayudantes</span><b>{quote.helpers} personas</b></div><div><span>Rango de precio</span><b>{formatRange(quote)}</b></div></div>
          {quote.ai && <div className="ai-usage-quote"><div className="quote-block-heading"><Sparkles size={17} /><b>Procesamiento con IA</b></div><div className="ai-usage-grid"><InfoMini label="Proveedor · modelo" value={`${quote.ai.provider} · ${quote.ai.model}`} /><InfoMini label="ID de intento" value={quote.ai.requestId || 'No informado'} /><InfoMini label="Imágenes analizadas" value={String(quote.ai.imagesAnalyzed)} /><InfoMini label="Tokens de entrada" value={quote.ai.inputTokens.toLocaleString('en-US')} /><InfoMini label="Tokens de salida" value={quote.ai.outputTokens.toLocaleString('en-US')} /><InfoMini label="Costo reportado" value={quote.ai.reportedCostUsd === null ? 'Desconocido' : `US$ ${quote.ai.reportedCostUsd.toFixed(6)}`} /><InfoMini label="Costo estimado" value={quote.ai.estimatedCostUsd === null ? 'No disponible' : `US$ ${quote.ai.estimatedCostUsd.toFixed(6)}`} /><InfoMini label="Tiempo de respuesta" value={quote.ai.responseSeconds === null ? 'No informado' : `${quote.ai.responseSeconds} s`} /></div></div>}
          <div className="quote-actions"><button className="button button-secondary" onClick={downloadPdf}><FilePdfIcon /> Descargar PDF</button><button className="button button-primary" onClick={requestService} disabled={busy}>{busy ? 'Enviando…' : 'Solicitar servicio'}<ArrowRight size={17} /></button></div>
          <button className="restart-link" onClick={reset}>Crear otra cotización</button>
        </section>}
      </section>

      <aside className="side-panel customer-side-panel">
        <div className="side-art"><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><div className="moving-box box-one">📦</div><div className="moving-box box-two">📦</div><div className="art-truck"><Truck size={67} strokeWidth={1.35} /></div><div className="art-spark">✦</div></div>
        <span className="side-label">COTIZA CON CONFIANZA</span><h2>Tu mudanza, más sencilla.</h2><p>Un inventario claro nos ayuda a estimar volumen, peso y el equipo ideal para tu traslado.</p>
        <ul className="benefits"><li><span><Check size={14} /></span> Analiza fotos con inteligencia artificial</li><li><span><Check size={14} /></span> Detecta incertidumbre y pide detalles</li><li><span><Check size={14} /></span> Recomienda vehículo y ayudantes</li><li><span><Check size={14} /></span> Prepara la cotización para descargar</li></ul>
        <div className="privacy-note"><span className="privacy-dot"/><span>Conexión activa con el backend configurado.</span></div>
      </aside>
    </main>
    {showAdminAccess && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !panelAccessBusy) setShowAdminAccess(false) }}><form className="request-modal panel-access-modal" role="dialog" aria-modal="true" aria-labelledby="panel-access-title" onSubmit={submitPanelAccess}><button className="modal-close" type="button" onClick={() => setShowAdminAccess(false)} aria-label="Cerrar"><X size={18} /></button><span className="section-kicker">ACCESO DEL NEGOCIO</span><h2 id="panel-access-title">Entrar al panel</h2><p>Ingresa el token configurado en el backend. El acceso se valida con la API y se conserva solo durante esta pestaña.</p><label className="field-label" htmlFor="panel-token">Token del panel</label><input id="panel-token" type="password" autoComplete="current-password" value={panelToken} onChange={(event) => setPanelToken(event.target.value)} required /><small>El backend de este proyecto usa una clave compartida. El registro de cuentas requiere una ruta de autenticación que todavía no está disponible.</small>{panelAccessError && <div className="error-banner" role="alert"><X size={16} />{panelAccessError}</div>}<div className="field-grid"><button className="button button-secondary" type="button" onClick={() => setShowAdminAccess(false)} disabled={panelAccessBusy}>Cancelar</button><button className="button button-primary" type="submit" disabled={panelAccessBusy || !panelToken.trim()}>{panelAccessBusy ? 'Validando…' : 'Validar acceso'}</button></div></form></div>}
    <footer className="footer"><span>© 2026 Cotiza Carga</span><span>Mudanzas y Transporte Inteligente</span></footer>
  </div>
}

function titleForStep(step: number) {
  return ['','Cotiza tu mudanza','Captura de evidencia','Análisis con IA','Inventario detectado','Información adicional requerida','Segunda evidencia','Inventario confirmado','Cotización final'][step]
}
function subtitleForStep(step: number) {
  return ['','Define el servicio, origen y destino.','Toma fotos de los objetos que deseas transportar.','La IA identifica los objetos y evalúa si la información es suficiente.','Revisa los objetos y cantidades identificadas en tus fotos.','Ayúdanos a aclarar el contenido de las cajas.','Agrega una foto o descripción para actualizar el inventario.','Confirma los artículos, el volumen y el peso estimados.','Revisa el vehículo recomendado, el rango de precio y los detalles de IA.'][step]
}
function messageOf(reason: unknown, fallback: string) { return reason instanceof Error ? reason.message : fallback }
function formatRange(quote: Quote) {
  const currency = quote.currency || 'USD'
  const locale = currency === 'USD' ? 'en-US' : 'es-CR'
  try {
    const format = new Intl.NumberFormat(locale, { style: 'currency', currency, maximumFractionDigits: 2 })
    return `${format.format(quote.minPrice)} – ${format.format(quote.maxPrice)}`
  } catch { return `US$${quote.minPrice.toLocaleString('en-US')} – US$${quote.maxPrice.toLocaleString('en-US')}` }
}

function CardHeading({ kicker, title, subtitle, icon }: { kicker: string; title: string; subtitle?: string; icon: React.ReactNode }) {
  return <div className="card-heading"><div><span className="section-kicker">{kicker}</span><h2>{title}</h2>{subtitle && <p className="muted">{subtitle}</p>}</div><span className="mini-icon">{icon}</span></div>
}
function BackButton({ onClick }: { onClick: () => void }) { return <button className="back-button" onClick={onClick}><ArrowLeft size={16} /> Volver</button> }
function PhotoStrip({ files, urls, onRemove }: { files: File[]; urls: string[]; onRemove: (index: number) => void }) {
  return <div className="photo-grid">{files.map((photo, index) => <div className="photo-thumb" key={`${photo.name}-${index}`}><img src={urls[index]} alt={`Foto ${index + 1}`} /><button onClick={() => onRemove(index)} aria-label={`Eliminar foto ${index + 1}`}><X size={14} /></button></div>)}</div>
}
function InventoryRow({ item }: { item: InventoryItem }) {
  return <div className="inventory-row"><span className="inventory-emoji">{item.icon}</span><span className="inventory-name">{item.name}{item.confidence != null && <small>{item.confidence}% confianza</small>}{(item.approximateMatch || item.requiresManualReview) && <small>Referencia aproximada · requiere revisión</small>}</span><b className={item.needsClarification || item.requiresManualReview ? 'uncertain-quantity' : ''}>× {item.quantity}</b></div>
}
function Choice({ active, icon, title, description, onClick }: { active: boolean; icon: React.ReactNode; title: string; description: string; onClick: () => void }) {
  return <button className={`choice-option ${active ? 'active' : ''}`} onClick={onClick}><span className="choice-icon">{icon}</span><span><b>{title}</b><small>{description}</small></span><ArrowRight size={16} /></button>
}
function InfoMini({ label, value }: { label: string; value: string }) { return <div><small>{label}</small><b>{value}</b></div> }
function FilePdfIcon() { return <span className="pdf-icon">PDF</span> }
