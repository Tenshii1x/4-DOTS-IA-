import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, ArrowRight, Camera, Check, CheckCircle2, ChevronDown, CircleHelp, ClipboardList, ImagePlus, Minus, Package, Plus, Sparkles, Truck, Weight, X } from 'lucide-react'
import AdminDashboard from './AdminDashboard'
import { api, ApiError, newKey, type Quote } from './api'
import {
  actionQueue, actionTitle, addCatalogLine, blockingActions, boxesText, buildAnswer, buildConfirmPayload, canSendPhoto, changeQuantity, createKeyring, draftFromSession, draftTotals, emptyTrasladoForm, missingData, parseMeasureText, setUserData, userDataProblem, type UserDataInput,
  formToTraslado, friendlyError, groupIdForArea, MAX_FOTOS_COTIZACION, MAX_FOTOS_GRUPO, mergeSimulated, methodLabel, pendingBoxCount, photoFormatProblem, photoRoom, photosUsed, quantityNotes, removeLine, sameTraslado,
  type AnswerMethod, type CatalogItem, type Draft, type EvidenceArea, type EvidencePhoto, type PendingAction, type ServerObject, type Session, type TrasladoForm,
} from './agentModel'

const stepLabels = ['Solicitud', 'Evidencia', 'Análisis IA', 'Cotización']
const ACCEPT_PHOTOS = 'image/jpeg,image/png,image/webp'
const REFRESH_CODES = new Set(['estado_incompatible', 'estado_inconsistente', 'accion_resuelta', 'accion_no_encontrada', 'identificadores_invalidos', 'confirmacion_degrada_datos'])

type ServiceOption = { codigo: string; nombre: string }
const firstArea = (): EvidenceArea => ({ id: 'area-1', name: 'Sala', photos: [] })

export default function App() {
  const [showAdmin, setShowAdmin] = useState(false)
  const [showAdminAccess, setShowAdminAccess] = useState(false)
  const [panelToken, setPanelToken] = useState('')
  const [panelAccessError, setPanelAccessError] = useState('')
  const [panelAccessBusy, setPanelAccessBusy] = useState(false)
  const [connectionStatus, setConnectionStatus] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [step, setStep] = useState(1)
  const [service, setService] = useState('')
  const [createdService, setCreatedService] = useState('')
  const [route, setRoute] = useState<TrasladoForm>(emptyTrasladoForm)
  const [areas, setAreas] = useState<EvidenceArea[]>([firstArea()])
  const [areaPhotoUrls, setAreaPhotoUrls] = useState<Record<string, string[]>>({})
  const [extraPhoto, setExtraPhoto] = useState<File | null>(null)
  const [extraPhotoUrl, setExtraPhotoUrl] = useState('')
  const [session, setSession] = useState<Session | null>(null)
  const [draft, setDraft] = useState<Draft>({ lines: [], removedIds: [] })
  const [suggested, setSuggested] = useState<Record<string, Partial<UserDataInput>>>({})
  const [simulated, setSimulated] = useState<boolean | null>(null)
  const [quote, setQuote] = useState<Quote | null>(null)
  const [requestId, setRequestId] = useState('')
  const [answerMethod, setAnswerMethod] = useState<AnswerMethod | null>(null)
  const [description, setDescription] = useState('')
  const [approxWeight, setApproxWeight] = useState('')
  const [newItemId, setNewItemId] = useState('')
  const [services, setServices] = useState<ServiceOption[]>([])
  const [catalog, setCatalog] = useState<CatalogItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const busyRef = useRef(false)
  const keys = useRef(createKeyring(newKey))

  useEffect(() => {
    const next = Object.fromEntries(areas.map((area) => [area.id, area.photos.map((photo) => URL.createObjectURL(photo.file))]))
    setAreaPhotoUrls(next)
    return () => Object.values(next).flat().forEach((url) => URL.revokeObjectURL(url))
  }, [areas])
  useEffect(() => {
    if (!extraPhoto) { setExtraPhotoUrl(''); return }
    const url = URL.createObjectURL(extraPhoto); setExtraPhotoUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [extraPhoto])
  useEffect(() => {
    let alive = true
    Promise.all([api.getServices(), api.getCatalogItems()]).then(([serviceRows, items]) => {
      if (!alive) return
      setConnectionStatus('connected')
      const available = serviceRows as ServiceOption[]
      setServices(available); setService(available.find((item) => inScope(item.codigo))?.codigo ?? '')
      setCatalog(items); setNewItemId(items[0]?.id ?? '')
    }).catch((reason) => { if (alive) { setConnectionStatus('offline'); setError(messageOf(reason, 'No se pudieron cargar los servicios y el catálogo.')) } })
    return () => { alive = false }
  }, [])

  const queue: PendingAction[] = session ? actionQueue(session) : []
  const blocking: PendingAction[] = session ? blockingActions(session) : []
  const currentAction = queue[0]
  const totals = draftTotals(draft)
  const statusText = connectionStatus === 'checking' ? 'Conectando API' : connectionStatus === 'offline' ? 'API sin conexión' : 'API conectada'

  /** Evita dobles envíos: una sola operación a la vez, aunque se pulse el botón varias veces. */
  async function guarded(task: () => Promise<void>) {
    if (busyRef.current) return
    busyRef.current = true; setBusy(true); setError(''); setSuccess('')
    try { await task() } finally { busyRef.current = false; setBusy(false) }
  }
  function go(next: number) { setError(''); setSuccess(''); setStep(next) }
  function resetAnswer() { setAnswerMethod(null); setDescription(''); setApproxWeight(''); setExtraPhoto(null) }

  /** El estado del backend es la fuente de verdad: reemplaza inventario, acciones, grupos y estado (sin acciones viejas). */
  function applySession(next: Session, options: { keepDraft?: boolean } = {}) {
    setSession(next)
    if (!options.keepDraft) setDraft(draftFromSession(next))
    resetAnswer()
  }
  async function refreshSession(): Promise<Session | null> {
    try { const next = await api.getSession(requestId); applySession(next); return next } catch { return null }
  }
  async function fail(reason: unknown, fallback: string) {
    setError(messageOf(reason, fallback))
    const code = reason instanceof ApiError ? reason.codigo : undefined
    if (code && REFRESH_CODES.has(code) && requestId) await refreshSession()
  }
  const keepKeyIfUnknown = (operation: string, reason: unknown) => { if (!(reason instanceof ApiError && reason.outcomeUnknown)) keys.current.release(operation) }

  function routeFor(next: Session): number { return actionQueue(next).length ? 5 : 7 }

  async function startRequest() {
    const parsed = formToTraslado(route)
    if (!parsed.ok) { setError(parsed.error); return }
    await guarded(async () => {
      try {
        if (requestId && createdService === service) { applySession(await api.updateTraslado(requestId, parsed.value), { keepDraft: true }); setStep(2); return }
        const result = await api.createRequest({ serviceType: service, traslado: parsed.value })
        setRequestId(result.id); setCreatedService(service); setSession(null); setSimulated(null)
        setAreas((current) => current.map((area) => ({ ...area, photos: area.photos.map((photo) => ({ ...photo, status: 'pending' as const })) })))
        setStep(2)
      } catch (reason) { setError(messageOf(reason, 'No se pudo iniciar la solicitud.')) }
    })
  }

  /** Envía solo las fotos pendientes (las ya procesadas no se reenvían) con un `grupo_id` estable por área y luego lee el inventario consolidado del backend. */
  async function analyzePhotos() {
    const pending = areas.flatMap((area) => area.photos.filter((photo) => photo.status === 'pending').map((photo) => ({ area, photo })))
    if (!areas.some((area) => area.photos.length)) { setError('Agrega al menos una foto a un área para continuar.'); return }
    await guarded(async () => {
      setStep(3)
      try {
        let flag = simulated
        for (const { area, photo } of pending) {
          const operation = `analyze:${photo.id}`
          try {
            const body = await api.analyzePhoto(requestId, photo.file, groupIdForArea(area), keys.current.keyFor(operation, `${groupIdForArea(area)}:${photo.file.name}:${photo.file.size}:${photo.file.lastModified}`))
            keys.current.release(operation); flag = mergeSimulated(flag, body)
            setAreas((current) => current.map((item) => item.id === area.id ? { ...item, photos: item.photos.map((p) => p.id === photo.id ? { ...p, status: 'done' as const } : p) } : item))
          } catch (reason) { keepKeyIfUnknown(operation, reason); setSimulated(flag); throw reason }
        }
        setSimulated(flag)
        const next = await api.getSession(requestId)
        if (!next.objetos.length) throw new Error('El backend no devolvió objetos para esta evidencia.')
        applySession(next); setStep(actionQueue(next).length ? 4 : 7)
      } catch (reason) { setError(messageOf(reason, 'No se pudieron analizar las fotos.')); if (!(reason instanceof ApiError && reason.outcomeUnknown)) setStep(2) }
    })
  }

  async function submitAnswer() {
    const action = currentAction
    if (!action || !session || !answerMethod) { setError('Elige cómo quieres responder.'); return }
    if (answerMethod === 'fotografia') {
      if (!extraPhoto) { setError('Agrega una foto.'); return }
      const problem = photoFormatProblem(extraPhoto)
      if (problem) { setError(problem); return }
      if (!canSendPhoto(session, action.grupoId)) { setError(friendlyError('limite_de_fotos', 409)); return }
    }
    let answer: Record<string, unknown> | null = null
    if (answerMethod !== 'fotografia') {
      try { answer = buildAnswer(action.id, answerMethod, { descripcion: description, pesoUnitarioKg: approxWeight ? Number(approxWeight) : undefined }) } catch (reason) { setError(messageOf(reason, 'Revisa la respuesta.')); return }
    }
    await guarded(async () => {
      const operation = answerMethod === 'fotografia' ? `photo:${action.id}` : 'respond'
      try {
        let next: Session
        if (answerMethod === 'fotografia' && extraPhoto) {
          const body = await api.analyzePhoto(requestId, extraPhoto, action.grupoId, keys.current.keyFor(operation, `${action.grupoId}:${extraPhoto.name}:${extraPhoto.size}:${extraPhoto.lastModified}`), action.id)
          keys.current.release(operation); setSimulated((previous) => mergeSimulated(previous, body)); next = await api.getSession(requestId)
        } else {
          next = await api.respond(requestId, answer as Record<string, unknown>, keys.current.keyFor(operation, `${session.version}:${JSON.stringify(answer)}`))
          keys.current.release(operation)
        }
        const hint = answerMethod === 'descripcion' && action.objetoId ? parseMeasureText(description) : null
        const stillMissing = hint && next.objetos.some((o) => o.id === action.objetoId && missingData(o).length > 0)
        if (hint && stillMissing) setSuggested((current) => ({ ...current, [action.objetoId as string]: hint }))
        applySession(next); setStep(routeFor(next))
      } catch (reason) { keepKeyIfUnknown(operation, reason); await fail(reason, 'No se pudo actualizar la información.') }
    })
  }

  async function settle(next: Session): Promise<Session> {
    let current = next
    for (let attempt = 0; attempt < 8 && (current.estado === 'calculating' || current.estado === 'analyzing'); attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 1000)); current = await api.getSession(requestId)
    }
    return current
  }

  /** Guarda el traslado si cambió (sube la versión e invalida la confirmación) y confirma con una `Idempotency-Key` propia de esta versión e inventario. */
  async function confirmInventory() {
    if (!session) return
    const parsed = formToTraslado(route)
    if (!parsed.ok) { setError(parsed.error); return }
    await guarded(async () => {
      let current = session
      try {
        if (!sameTraslado(parsed.value, current.traslado)) { current = await api.updateTraslado(requestId, parsed.value); applySession(current, { keepDraft: true }) }
      } catch (reason) { await fail(reason, 'No se pudo guardar el traslado.'); return }
      const payload = buildConfirmPayload(draft)
      try {
        let after = await api.confirm(requestId, payload, keys.current.keyFor('confirm', `${current.version}:${JSON.stringify(payload)}`))
        keys.current.release('confirm'); after = await settle(after)
        applySession(after)
        if (after.estado === 'completed') { setQuote(await api.getQuote(requestId)); setStep(8) }
        else if (after.estado === 'manual_review') setStep(9)
        else setStep(actionQueue(after).length ? 4 : 7)
      } catch (reason) { keepKeyIfUnknown('confirm', reason); await fail(reason, 'No se pudo generar la cotización.') }
    })
  }

  function pickExtraPhoto(files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    const problem = photoFormatProblem(file)
    if (problem) { setError(problem); return }
    setExtraPhoto(file); setError('')
  }

  function addArea() { setAreas((current) => [...current, { id: `area-${crypto.randomUUID().slice(0, 8)}`, name: 'Otra área', photos: [] }]) }
  function updateArea(id: string, update: Partial<EvidenceArea>) { setAreas((current) => current.map((area) => area.id === id ? { ...area, ...update } : area)) }
  function addAreaPhotos(id: string, files: FileList | null) {
    const area = areas.find((item) => item.id === id)
    const selected = Array.from(files ?? [])
    if (!area || !selected.length) return
    const problem = selected.map(photoFormatProblem).find(Boolean)
    if (problem) { setError(problem); return }
    const room = photoRoom(areas, area, session?.grupos.find((g) => g.grupoId === groupIdForArea(area))?.intentosUsuario ?? 0, session ? photosUsed(session) : 0)
    const accepted = selected.slice(0, room)
    if (!accepted.length) { setError(`Máximo ${MAX_FOTOS_GRUPO} fotografías por área y ${MAX_FOTOS_COTIZACION} por cotización.`); return }
    setAreas((current) => current.map((item) => item.id === id ? { ...item, photos: [...item.photos, ...accepted.map((file): EvidencePhoto => ({ id: crypto.randomUUID(), file, status: 'pending' }))] } : item))
    setError(accepted.length < selected.length ? `Solo caben ${MAX_FOTOS_GRUPO} fotografías por área y ${MAX_FOTOS_COTIZACION} por cotización: se agregaron ${accepted.length}.` : '')
  }

  const changeQty = (key: string, amount: number) => setDraft((current) => changeQuantity(current, key, amount))
  const applyUserData = (key: string, input: UserDataInput) => setDraft((current) => setUserData(current, key, input))
  const removeItem = (key: string) => setDraft((current) => removeLine(current, key))
  function addInventoryItem() {
    const candidate = catalog.find((item) => item.id === newItemId)
    if (candidate) setDraft((current) => addCatalogLine(current, candidate, `nuevo-${crypto.randomUUID()}`))
  }

  async function requestService() {
    await guarded(async () => {
      try {
        const result = await api.requestService(requestId)
        setQuote(await api.getQuote(requestId))
        setSuccess(`Solicitud enviada correctamente. Referencia: ${result.reference}`)
      } catch (reason) { setError(messageOf(reason, 'No se pudo enviar la solicitud de servicio.')) }
    })
  }

  function reset() {
    setSuggested({}); setStep(1); setAreas([firstArea()]); resetAnswer(); setSession(null); setDraft({ lines: [], removedIds: [] }); setQuote(null); setRequestId(''); setCreatedService(''); setSimulated(null)
    setRoute(emptyTrasladoForm); setError(''); setSuccess('')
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
      <div className="topbar-right"><span className={`demo-pill ${connectionStatus === 'connected' ? 'connected' : ''}`} role="status" aria-live="polite" title={statusText}><span />{statusText}</span><button className="admin-entry" onClick={openAdmin}><ClipboardList size={16} /><span>Panel del negocio</span></button></div>
    </header>

    <main className="main-layout customer-layout">
      <section className="workspace">
        <div className="eyebrow"><span className="eyebrow-icon"><Sparkles size={15} /></span> COTIZACIÓN INTELIGENTE</div>
        <h1>{titleForStep(step)}</h1>
        <p className="lead">{subtitleForStep(step)}</p>
        <nav className="stepper" aria-label="Progreso de cotización">{stepLabels.map((label, index) => { const progressStep = Math.min(step, 4); return <div className={`stepper-item ${progressStep === index + 1 ? 'active' : ''} ${progressStep > index + 1 ? 'done' : ''}`} key={label}><span className="step-number">{progressStep > index + 1 ? <Check size={14} /> : index + 1}</span><span>{label}</span></div> })}</nav>

        {simulated === true && <div className="demo-banner" role="status"><Sparkles size={14} />Modo demostración — Datos simulados</div>}
        {error && <div className="error-banner" role="alert"><X size={17} />{error}</div>}
        {success && <div className="success-banner" role="status"><CheckCircle2 size={17} />{success}</div>}

        {step === 1 && <section className="form-card">
          <CardHeading kicker="INICIO DE SOLICITUD" title="Cotiza tu mudanza" icon={<Truck size={20} />} />
          <label className="field-label" htmlFor="service">Tipo de servicio</label>
          <div className="select-wrap"><Truck size={17} /><select id="service" value={service} onChange={(event) => setService(event.target.value)} disabled={!services.length}><option value="">{services.length ? 'Selecciona un servicio' : 'Cargando servicios…'}</option>{services.map((item) => <option key={item.codigo} value={item.codigo} disabled={!inScope(item.codigo)}>{inScope(item.codigo) ? item.nombre : `${item.nombre} (fuera del alcance de la demo)`}</option>)}</select><ChevronDown size={16} /></div>
          <TrasladoFields idPrefix="s1" value={route} onChange={setRoute} showRoute />
          <div className="hint-box"><Sparkles size={18} /><span>La IA analizará tus fotos para identificar los objetos y estimar el espacio necesario.</span></div>
          <button className="button button-primary button-full" onClick={startRequest} disabled={busy || !service || !route.origin.trim() || !route.destination.trim()}>{busy ? 'Preparando solicitud…' : 'Comenzar'}<ArrowRight size={18} /></button>
        </section>}

        {step === 2 && <section className="form-card">
          <BackButton onClick={() => go(1)} /><CardHeading kicker="PASO 2 · CAPTURA DE EVIDENCIA" title="Toma fotos de tus espacios" subtitle={`Incluye los muebles, las cajas y los objetos que vas a trasladar. Máximo ${MAX_FOTOS_GRUPO} fotos por área y ${MAX_FOTOS_COTIZACION} por cotización.`} icon={<ImagePlus size={20} />} />
          <div className="inventory-list">{areas.map((evidenceArea, areaIndex) => <section className="inventory-row evidence-area" key={evidenceArea.id}>
            <div className="evidence-area-head"><div><b>Área {areaIndex + 1}</b><small>Agrega una segunda foto de la misma área si hace falta ({evidenceArea.photos.length} de {MAX_FOTOS_GRUPO}).</small></div>{areas.length > 1 && !evidenceArea.photos.some((photo) => photo.status === 'done') && <button className="icon-button" type="button" aria-label={`Quitar área ${areaIndex + 1}`} onClick={() => setAreas((current) => current.filter((area) => area.id !== evidenceArea.id))}><X size={16} /></button>}</div>
            <label className="field-label" htmlFor={`room-${evidenceArea.id}`}>Habitación / área</label>
            <select id={`room-${evidenceArea.id}`} value={evidenceArea.name} onChange={(event) => updateArea(evidenceArea.id, { name: event.target.value })}><option>Sala</option><option>Cocina</option><option>Habitación</option><option>Baño</option><option>Oficina</option><option>Bodega</option><option>Otra área</option></select>
            <div className="photo-actions"><label className="photo-action"><input type="file" accept={ACCEPT_PHOTOS} capture="environment" onChange={(event) => { addAreaPhotos(evidenceArea.id, event.target.files); event.currentTarget.value = '' }} /><span><Camera size={21} /></span><b>Tomar foto</b><small>Abre la cámara</small></label><label className="photo-action"><input type="file" accept={ACCEPT_PHOTOS} multiple onChange={(event) => { addAreaPhotos(evidenceArea.id, event.target.files); event.currentTarget.value = '' }} /><span><ImagePlus size={21} /></span><b>Galería</b><small>Elige imágenes</small></label></div>
            {(areaPhotoUrls[evidenceArea.id]?.length ?? 0) > 0 && <PhotoStrip photos={evidenceArea.photos} urls={areaPhotoUrls[evidenceArea.id]} onRemove={(photoId) => updateArea(evidenceArea.id, { photos: evidenceArea.photos.filter((photo) => photo.id !== photoId) })} />}
          </section>)}</div>
          <button className="button button-secondary button-full" type="button" onClick={addArea}><Plus size={17} />Agregar otra habitación o área</button>
          <button className="button button-primary button-full" onClick={analyzePhotos} disabled={busy}>{busy ? 'Analizando imágenes…' : areas.some((area) => area.photos.some((photo) => photo.status === 'pending')) ? 'Analizar imágenes' : 'Continuar'}<Sparkles size={17} /></button>
        </section>}

        {step === 3 && <section className="form-card analysis-card"><span className="analysis-orbit"><span><Sparkles size={47} /></span></span><span className="section-kicker">PASO 3 · ANÁLISIS CON IA</span><h2>{busy ? 'Analizando tus objetos con inteligencia artificial' : 'No recibimos la confirmación del análisis'}</h2><p>{busy ? 'Identificamos los objetos, contamos cantidades y estimamos volumen y peso.' : 'Puedes reintentar esta misma acción: solo se reenvían las fotos que aún no se procesaron.'}</p>{busy && <><div className="analysis-progress"><span /></div><div className="analysis-checks"><span><CheckCircle2 size={17} /> Detectando objetos...</span><span><CheckCircle2 size={17} /> Contando cantidades...</span><span><CheckCircle2 size={17} /> Estimando volumen y peso...</span><span className="analysis-current"><span className="spinner" /> Verificando información...</span></div></>}<span className="analysis-mode">Procesando con el proveedor configurado en backend</span>{!busy && <button className="button button-primary button-full" onClick={analyzePhotos}>Reintentar análisis<ArrowRight size={18} /></button>}</section>}

        {step === 4 && session && <section className="form-card">
          <BackButton onClick={() => go(2)} /><CardHeading kicker="PASO 4 · INVENTARIO DETECTADO" title="Estos son los objetos que identificamos" subtitle="Revisa el inventario preliminar antes de continuar." icon={<Package size={20} />} />
          <div className="inventory-list">{session.objetos.map((item) => <InventoryRow key={item.id ?? item.nombre} item={item} />)}</div>
          {queue.length > 0 && <div className="uncertainty-box"><span className="uncertainty-icon">!</span><div><b>{blocking.length ? 'Necesitamos más información' : 'Conviene aclarar un dato'}</b>{pendingBoxCount(session) > 0 && <p>Detectamos {boxesText(pendingBoxCount(session))}.</p>}{queue.map((action) => <p key={action.id}>{action.bloquea ? '' : '(Recomendado) '}{action.pregunta}</p>)}</div></div>}
          {quantityNotes(session).map((note) => <div className="uncertainty-box" key={note.id}><span className="uncertainty-icon">i</span><div><b>Revisa las cantidades</b><p>{note.pregunta}</p></div></div>)}
          <button className="button button-primary button-full" onClick={() => go(queue.length ? 5 : 7)}>Continuar<ArrowRight size={18} /></button>
        </section>}

        {step === 5 && session && !currentAction && <section className="form-card"><BackButton onClick={() => go(4)} /><CardHeading kicker="PASO 5 · INFORMACIÓN ADICIONAL" title="No hay preguntas pendientes" icon={<CircleHelp size={22} />} /><button className="button button-primary button-full" onClick={() => go(7)}>Continuar<ArrowRight size={18} /></button></section>}

        {step === 5 && session && currentAction && <section className="form-card">
          <BackButton onClick={() => go(4)} /><CardHeading kicker={`PASO 5 · INFORMACIÓN ADICIONAL${currentAction.bloquea ? '' : ' · RECOMENDADO'}${queue.length > 1 ? ` · 1 de ${queue.length}` : ''}`} title={actionTitle(currentAction.tipo)} subtitle={currentAction.pregunta} icon={<CircleHelp size={22} />} />
          {currentAction.tipo === 'confirmar_contenido' && pendingBoxCount(session) > 0 && <div className="uncertainty-box large"><span className="uncertainty-icon">!</span><div><b>Detectamos {boxesText(pendingBoxCount(session))}</b><p>Sin conocer el contenido, el peso y la cotización pueden variar.</p></div></div>}
          <p className="field-label choice-title">¿Cómo quieres brindarnos la información?</p>
          <div className="choice-list">{currentAction.metodos.map((method) => { const photoBlocked = method === 'fotografia' && !canSendPhoto(session, currentAction.grupoId); const label = methodLabel(method); return <Choice key={method} active={answerMethod === method} disabled={photoBlocked} icon={method === 'fotografia' ? <Camera /> : method === 'descripcion' ? <ClipboardList /> : method === 'peso_manual' ? <Weight /> : <CircleHelp />} title={label.title} description={photoBlocked ? 'Esta área ya tiene el máximo de fotos' : label.description} onClick={() => setAnswerMethod(method)} /> })}</div>
          <button className="button button-primary button-full" disabled={!answerMethod} onClick={() => go(6)}>Continuar<ArrowRight size={18} /></button>
          {!currentAction.bloquea && <><button className="button button-secondary button-full" onClick={() => go(7)}>Omitir por ahora</button><p className="muted">Si la omites, la cotización puede quedar en revisión hasta aclarar este dato.</p></>}
        </section>}

        {step === 6 && session && currentAction && answerMethod && <section className="form-card">
          <BackButton onClick={() => go(5)} /><CardHeading kicker="PASO 6 · SEGUNDA EVIDENCIA" title={answerMethod === 'fotografia' ? 'Agrega una foto' : answerMethod === 'descripcion' ? 'Describe el contenido' : answerMethod === 'peso_manual' ? 'Indica un peso aproximado' : 'Continuar sin más detalles'} subtitle="Esta información ayuda a actualizar el inventario y la estimación." icon={<ImagePlus size={20} />} />
          {answerMethod === 'fotografia' && <><p className="muted">Se enviará una foto para esta pregunta; cada área admite como máximo {MAX_FOTOS_GRUPO} fotos.</p><div className="photo-actions"><label className="photo-action"><input type="file" accept={ACCEPT_PHOTOS} capture="environment" onChange={(event) => { pickExtraPhoto(event.target.files); event.currentTarget.value = '' }} /><span><Camera size={21} /></span><b>Tomar otra foto</b><small>Abre la cámara</small></label><label className="photo-action"><input type="file" accept={ACCEPT_PHOTOS} onChange={(event) => { pickExtraPhoto(event.target.files); event.currentTarget.value = '' }} /><span><ImagePlus size={21} /></span><b>Galería</b><small>Elige una imagen</small></label></div>{extraPhoto && <PhotoStrip photos={[{ id: 'extra', file: extraPhoto, status: 'pending' }]} urls={[extraPhotoUrl]} onRemove={() => setExtraPhoto(null)} />}</>}
          {answerMethod === 'descripcion' && <><label className="field-label" htmlFor="description">Tu respuesta</label><textarea id="description" rows={5} maxLength={300} value={description} onChange={(event) => setDescription(event.target.value)} placeholder={currentAction.tipo === 'confirmar_contenido' ? 'Ej. Cajas de libros; o 2 de ropa y 3 de utensilios de cocina…' : 'Escribe tu respuesta…'} /><div className="character-count">{description.length}/300</div></>}
          {answerMethod === 'peso_manual' && <div className="weight-entry"><label className="field-label" htmlFor="weight">Peso aproximado de cada unidad</label><div><input id="weight" type="number" min="1" max="5000" value={approxWeight} onChange={(event) => setApproxWeight(event.target.value)} placeholder="Ej. 20" /><span>kg</span></div><p>Si no tienes una cifra exacta, usa tu mejor estimación.</p></div>}
          {answerMethod === 'desconocido' && <div className="unknown-note"><CircleHelp size={20} /><span>Usaremos una estimación general y el negocio podrá revisar este dato.</span></div>}
          <button className="button button-primary button-full" onClick={submitAnswer} disabled={busy}>{busy ? 'Actualizando inventario…' : answerMethod === 'fotografia' ? 'Enviar foto' : 'Actualizar inventario'}<ArrowRight size={18} /></button>
        </section>}

        {step === 7 && session && <section className="form-card">
          <BackButton onClick={() => go(4)} /><CardHeading kicker="PASO 7 · INVENTARIO CONFIRMADO" title="Confirma tu inventario" subtitle="Puedes cambiar las cantidades o agregar otros artículos." icon={<Package size={20} />} />
          {session.estado === 'manual_review' && session.motivo && <div className="uncertainty-box"><span className="uncertainty-icon">!</span><div><b>Revisión pendiente</b><p>{session.motivo}</p></div></div>}
          {quantityNotes(session).map((note) => <div className="uncertainty-box" key={note.id}><span className="uncertainty-icon">i</span><div><b>Revisa las cantidades</b><p>{note.pregunta}</p></div></div>)}
          <div className="inventory-list editable-inventory">{draft.lines.map((line) => <div className="inventory-row" key={line.key}><span className="inventory-emoji">📦</span><span className="inventory-name">{line.obj.nombre}{line.obj.contenido && <small>Contenido: {line.obj.contenido}</small>}</span><div className="qty-control"><button onClick={() => changeQty(line.key, -1)} aria-label={`Quitar ${line.obj.nombre}`}><Minus size={14} /></button><span>{line.obj.cantidad}</span><button onClick={() => changeQty(line.key, 1)} aria-label={`Agregar ${line.obj.nombre}`}><Plus size={14} /></button></div><button className="remove-item" aria-label={`Eliminar ${line.obj.nombre}`} onClick={() => removeItem(line.key)}><X size={14} /></button></div>)}</div>
          <MissingDataList draft={draft} suggested={suggested} onApply={applyUserData} />
          <div className="add-item-row"><select value={newItemId} onChange={(event) => setNewItemId(event.target.value)} aria-label="Artículo para agregar" disabled={!catalog.length}><option value="">{catalog.length ? 'Selecciona un artículo' : 'No hay artículos en el catálogo'}</option>{catalog.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}</select><button className="button button-secondary" onClick={addInventoryItem} disabled={!newItemId}><Plus size={15} /> Agregar artículo</button></div>
          <div className="estimate-grid"><div><Package size={19} /><span>Volumen estimado</span><b>{totals.volumeM3.toFixed(1)} m³</b></div><div><Weight size={19} /><span>Peso estimado</span><b>{totals.weightKg.toLocaleString('es-CR')} kg</b></div></div>
          {totals.unknownWeight > 0 && <p className="muted">{totals.unknownWeight} artículo(s) sin peso conocido: el negocio los revisará.</p>}
          <CardHeading kicker="TRASLADO" title="Datos del traslado" icon={<Truck size={20} />} />
          <TrasladoFields idPrefix="s7" value={route} onChange={setRoute} showRoute defaultOpen />
          <div className="hint-box hint-green"><CheckCircle2 size={18} /><span>Pesos y dimensiones son referencias del catálogo, no mediciones de tus fotos. El inventario confirmado se usará para calcular la recomendación de transporte.</span></div>
          <button className="button button-primary button-full" onClick={confirmInventory} disabled={busy || draft.lines.length === 0}>{busy ? 'Calculando cotización…' : 'Confirmar inventario'}<Check size={17} /></button>
        </section>}

        {step === 8 && quote && <section className="form-card quote-card">
          <div className="quote-success"><span className="success-icon"><CheckCircle2 size={28} /></span><div><span className="section-kicker">COTIZACIÓN {quote.id}</span><h2>Tu cotización está lista</h2><p className="muted">Inventario confirmado · estimación experimental del MVP</p></div></div>
          <div className="quote-inventory"><div className="quote-block-heading"><Package size={17} /><b>Inventario confirmado</b></div>{(session?.objetos ?? []).map((item) => <div className="quote-item" key={item.id ?? item.nombre}><span>📦 {item.nombre}</span><b>× {item.cantidad}</b></div>)}</div>
          <div className="quote-stats"><div><Package size={19} /><span>Volumen total estimado</span><strong>{quote.volumeM3 === null ? '—' : `${quote.volumeM3} m³`}</strong></div><div><Weight size={19} /><span>Peso total estimado</span><strong>{quote.weightKg === null ? '—' : `${quote.weightKg.toLocaleString('es-CR')} kg`}</strong></div></div>
          <div className="vehicle-card"><span className="vehicle-icon"><Truck size={28} /></span><div><span>Vehículo recomendado</span><strong>{quote.vehicle}</strong>{quote.vehicleCapacityM3 !== undefined && <small>Capacidad aproximada {quote.vehicleCapacityM3} m³</small>}</div><span className="vehicle-badge">Recomendado</span></div>
          <div className="quote-summary-grid"><div><span>Ayudantes</span><b>{quote.helpers === null ? '—' : `${quote.helpers} ${quote.helpers === 1 ? 'persona' : 'personas'}`}</b></div><div><span>Rango de precio (estimación)</span><b>{formatRange(quote)}</b></div></div>
          <div className="quote-summary-grid"><div><span>Caso</span><b>{quote.casoId ?? 'Pendiente'}</b></div><div><span>Seguimiento</span><b>{quote.trackingUrl ? <a href={quote.trackingUrl} target="_blank" rel="noopener noreferrer">Ver estado del caso</a> : 'No disponible'}</b></div></div>
          <p className="muted">Precio estimado experimental del MVP, sujeto a confirmación del servicio. El peso y las dimensiones son referencias del catálogo, no mediciones de las fotografías.</p>
          <div className="quote-actions">{quote.pdfUrl ? <a className="button button-secondary" href={quote.pdfUrl} target="_blank" rel="noopener noreferrer" download><FilePdfIcon /> Abrir o descargar PDF</a> : <button className="button button-secondary" onClick={requestService} disabled={busy}><FilePdfIcon /> PDF no disponible · reintentar</button>}<button className="button button-primary" onClick={requestService} disabled={busy}>{busy ? 'Enviando…' : 'Solicitar servicio'}<ArrowRight size={17} /></button></div>
          <button className="restart-link" onClick={reset}>Crear otra cotización</button>
        </section>}

        {step === 9 && session && <section className="form-card">
          <BackButton onClick={() => go(7)} /><CardHeading kicker="REVISIÓN DE LA SOLICITUD" title="Necesitamos revisar tu solicitud" subtitle="No se genera un precio automático hasta resolver este punto." icon={<CircleHelp size={22} />} />
          <div className="uncertainty-box large"><span className="uncertainty-icon">!</span><div><b>Motivo</b><p>{session.motivo ?? 'El negocio debe revisar esta solicitud.'}</p></div></div>
          <TrasladoFields idPrefix="s9" value={route} onChange={setRoute} showRoute defaultOpen />
          <MissingDataList draft={draft} suggested={suggested} onApply={applyUserData} />
          <p className="muted">Si el motivo es un dato del traslado o del peso y las medidas de un artículo, corrígelo y reconfirma. Si no, el negocio revisará tu solicitud (referencia {requestId}) y te indicará el precio.</p>
          {queue.length > 0 && <button className="button button-secondary button-full" onClick={() => go(5)} disabled={busy}>Responder preguntas pendientes ({queue.length})<ArrowRight size={17} /></button>}
          <button className="button button-primary button-full" onClick={confirmInventory} disabled={busy}>{busy ? 'Reconfirmando…' : 'Guardar cambios y reconfirmar'}<Check size={17} /></button>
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

const inScope = (code: string) => code === 'mudanza'
function titleForStep(step: number) {
  return ['','Cotiza tu mudanza','Captura de evidencia','Análisis con IA','Inventario detectado','Información adicional requerida','Segunda evidencia','Inventario confirmado','Cotización final','Revisión de la solicitud'][step]
}
function subtitleForStep(step: number) {
  return ['','Define el servicio, origen y destino.','Toma fotos de los objetos que deseas transportar.','La IA identifica los objetos y evalúa si la información es suficiente.','Revisa los objetos y cantidades identificadas en tus fotos.','Ayúdanos a aclarar los datos que faltan.','Agrega una foto o descripción para actualizar el inventario.','Confirma los artículos, el volumen y el peso estimados.','Revisa el vehículo recomendado, el rango de precio y el PDF.','Tu cotización necesita un dato más o una revisión del negocio.'][step]
}
function messageOf(reason: unknown, fallback: string) { return reason instanceof Error ? reason.message : fallback }
function formatRange(quote: Quote) {
  const currency = quote.currency || 'USD'
  const locale = currency === 'USD' ? 'en-US' : 'es-CR'
  try {
    const format = new Intl.NumberFormat(locale, { style: 'currency', currency, maximumFractionDigits: 2 })
    return `${format.format(quote.minPrice)} – ${format.format(quote.maxPrice)}`
  } catch { return `${currency} ${quote.minPrice.toLocaleString('en-US')} – ${quote.maxPrice.toLocaleString('en-US')}` }
}

function CardHeading({ kicker, title, subtitle, icon }: { kicker: string; title: string; subtitle?: string; icon: React.ReactNode }) {
  return <div className="card-heading"><div><span className="section-kicker">{kicker}</span><h2>{title}</h2>{subtitle && <p className="muted">{subtitle}</p>}</div><span className="mini-icon">{icon}</span></div>
}
function BackButton({ onClick }: { onClick: () => void }) { return <button className="back-button" onClick={onClick}><ArrowLeft size={16} /> Volver</button> }
function PhotoStrip({ photos, urls, onRemove }: { photos: EvidencePhoto[]; urls: string[]; onRemove: (photoId: string) => void }) {
  return <div className="photo-grid">{photos.map((photo, index) => <div className="photo-thumb" key={photo.id}><img src={urls[index]} alt={`Foto ${index + 1}`} />{photo.status === 'done' ? <span className="photo-done" title="Ya analizada"><Check size={12} /></span> : <button onClick={() => onRemove(photo.id)} aria-label={`Eliminar foto ${index + 1}`}><X size={14} /></button>}</div>)}</div>
}
function InventoryRow({ item }: { item: ServerObject }) {
  return <div className="inventory-row"><span className="inventory-emoji">📦</span><span className="inventory-name">{item.nombre}{item.contenido && <small>Contenido: {item.contenido}</small>}{item.requiere_revision && <small>Referencia aproximada · requiere revisión</small>}</span><b className={item.requiere_revision ? 'uncertain-quantity' : ''}>× {item.cantidad}</b></div>
}
function Choice({ active, icon, title, description, onClick, disabled = false }: { active: boolean; icon: React.ReactNode; title: string; description: string; onClick: () => void; disabled?: boolean }) {
  return <button className={`choice-option ${active ? 'active' : ''}`} onClick={onClick} disabled={disabled}><span className="choice-icon">{icon}</span><span><b>{title}</b><small>{description}</small></span><ArrowRight size={16} /></button>
}
/** Peso y medidas faltantes: la persona puede aportarlos (origen «usuario»). Nada se inventa ni se toma del catálogo por ella. */
function MissingDataList({ draft, suggested, onApply }: { draft: Draft; suggested: Record<string, Partial<UserDataInput>>; onApply: (key: string, input: UserDataInput) => void }) {
  const lines = draft.lines.filter((line) => missingData(line.obj).length > 0)
  if (!lines.length) return null
  return <div className="missing-data">
    <div className="uncertainty-box"><span className="uncertainty-icon">!</span><div><b>Faltan datos de algunos artículos</b><p>Sin peso y medidas el sistema no puede calcular el precio. Si los conoces, escríbelos; si no, confirma igual y el negocio revisará la solicitud.</p></div></div>
    {lines.map((line) => <MissingDataRow key={`${line.key}:${JSON.stringify(suggested[line.obj.id ?? ''] ?? null)}`} initial={suggested[line.obj.id ?? '']} name={line.obj.nombre} missing={missingData(line.obj)} onApply={(input) => onApply(line.key, input)} />)}
  </div>
}
function MissingDataRow({ name, initial, missing, onApply }: { name: string; initial?: Partial<UserDataInput>; missing: Array<'peso' | 'medidas'>; onApply: (input: UserDataInput) => void }) {
  const [input, setInput] = useState<UserDataInput>({ pesoKg: missing.includes('peso') ? initial?.pesoKg ?? '' : '', largo: missing.includes('medidas') ? initial?.largo ?? '' : '', ancho: missing.includes('medidas') ? initial?.ancho ?? '' : '', alto: missing.includes('medidas') ? initial?.alto ?? '' : '' })
  const [problem, setProblem] = useState('')
  const set = (patch: Partial<UserDataInput>) => { setInput((current) => ({ ...current, ...patch })); setProblem('') }
  const id = `md-${name.replace(/\W+/g, '-')}`
  const apply = () => {
    const found = userDataProblem(input)
    if (found) { setProblem(found); return }
    if (!input.pesoKg.trim() && !input.largo.trim()) { setProblem('Escribe al menos un dato.'); return }
    onApply(input)
  }
  return <div className="missing-row">
    <b>{name}</b><small className="field-hint">Falta: {missing.join(' y ')}</small>{initial && <p className="field-hint">Tomamos estos valores de tu texto. Revísalos y pulsa «Usar estos datos» para confirmarlos.</p>}
    {missing.includes('peso') && <><label className="field-label" htmlFor={`${id}-kg`}>Peso aproximado por unidad (kg)</label><input id={`${id}-kg`} inputMode="decimal" value={input.pesoKg} onChange={(event) => set({ pesoKg: event.target.value })} placeholder="Ej. 35" /></>}
    {missing.includes('medidas') && <><label className="field-label" htmlFor={`${id}-l`}>Medidas por unidad (cm): largo, ancho y alto</label><div className="measure-grid"><input id={`${id}-l`} aria-label="Largo en cm" inputMode="decimal" value={input.largo} onChange={(event) => set({ largo: event.target.value })} placeholder="Largo" /><input aria-label="Ancho en cm" inputMode="decimal" value={input.ancho} onChange={(event) => set({ ancho: event.target.value })} placeholder="Ancho" /><input aria-label="Alto en cm" inputMode="decimal" value={input.alto} onChange={(event) => set({ alto: event.target.value })} placeholder="Alto" /></div></>}
    {problem && <p className="field-error" role="alert">{problem}</p>}
    <button type="button" className="button button-secondary" onClick={apply}>Usar estos datos</button>
  </div>
}

function TrasladoFields({ idPrefix, value, onChange, showRoute = false, defaultOpen = false }: { idPrefix: string; value: TrasladoForm; onChange: (next: TrasladoForm) => void; showRoute?: boolean; defaultOpen?: boolean }) {
  const set = (patch: Partial<TrasladoForm>) => onChange({ ...value, ...patch })
  return <div className="traslado-fields">
    {showRoute && <div className="field-grid"><div><label className="field-label" htmlFor={`${idPrefix}-origin`}>Origen</label><input id={`${idPrefix}-origin`} value={value.origin} onChange={(event) => set({ origin: event.target.value })} placeholder="Ciudad o dirección de origen" /></div><div><label className="field-label" htmlFor={`${idPrefix}-destination`}>Destino</label><input id={`${idPrefix}-destination`} value={value.destination} onChange={(event) => set({ destination: event.target.value })} placeholder="Ciudad o dirección de destino" /></div></div>}
    <label className="field-label" htmlFor={`${idPrefix}-distance`}>Distancia aproximada (km)</label>
    <input id={`${idPrefix}-distance`} inputMode="decimal" value={value.distance} onChange={(event) => set({ distance: event.target.value })} placeholder="Ej. 12" />
    <small className="field-hint">Si la dejas vacía, la cotización pasará a revisión hasta conocer la distancia.</small>
    <details className="access-details" open={defaultOpen}><summary>Pisos, elevadores y acceso</summary>
      <div className="field-grid"><div><label className="field-label" htmlFor={`${idPrefix}-floor-o`}>Piso en origen (0 = planta baja)</label><input id={`${idPrefix}-floor-o`} type="number" min="0" max="100" value={value.floorO} onChange={(event) => set({ floorO: event.target.value })} /></div><div><label className="field-label" htmlFor={`${idPrefix}-floor-d`}>Piso en destino</label><input id={`${idPrefix}-floor-d`} type="number" min="0" max="100" value={value.floorD} onChange={(event) => set({ floorD: event.target.value })} /></div></div>
      <div className="check-grid"><label className="check-row"><input type="checkbox" checked={value.liftO} onChange={(event) => set({ liftO: event.target.checked })} />Elevador en origen</label><label className="check-row"><input type="checkbox" checked={value.liftD} onChange={(event) => set({ liftD: event.target.checked })} />Elevador en destino</label></div>
      <label className="field-label" htmlFor={`${idPrefix}-access`}>Tipo de acceso</label>
      <select id={`${idPrefix}-access`} value={value.access} onChange={(event) => set({ access: event.target.value })}><option value="normal">Normal</option><option value="restringido">Restringido</option><option value="dificil">Difícil</option></select>
    </details>
  </div>
}
function FilePdfIcon() { return <span className="pdf-icon">PDF</span> }
