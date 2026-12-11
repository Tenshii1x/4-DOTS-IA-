(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var archivo = null, urlPrevia = null, TOKEN_KEY = "ai_lab_token";
  // Configuración del servidor (modelos autorizados, modo real) y resultados de la foto actual, SOLO en memoria
  // (para comparar modelos). Nunca se guardan en sessionStorage/localStorage ni en disco.
  var cfg = null, resultados = {};
  // Guards contra peticiones simultáneas: una sola conexión y un solo análisis en curso.
  var conectando = false, enviando = false;

  function txt(tag, text, cls) { var e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; }
  function mostrar(el, on) { el.classList.toggle("hidden", !on); }
  function fmtNull(v) { return v === null || v === undefined ? null : v; }
  function errorBox(el, msg) { el.textContent = msg; mostrar(el, !!msg); }

  function liberarPrevia() {
    if (urlPrevia) { URL.revokeObjectURL(urlPrevia); urlPrevia = null; }
  }

  async function api(path, opts) {
    opts = opts || {}; opts.headers = Object.assign({ "X-Lab-Token": $("token").value }, opts.headers || {});
    var r = await fetch(path, opts), j = null;
    try { j = await r.json(); } catch (e) { /* cuerpo no JSON */ }
    return { ok: r.ok, status: r.status, json: j };
  }
  function mensajeError(r) {
    if (r.json && r.json.error) return r.status + " · " + r.json.error.codigo + ": " + r.json.error.mensaje;
    if (r.json && r.json.detail) return r.status + " · " + JSON.stringify(r.json.detail);
    return "Error " + r.status;
  }

  async function conectar() {
    if (conectando) return;
    conectando = true; $("entrar").disabled = true;
    try {
      errorBox($("estado-acceso"), "");
      var r;
      try { r = await api("/config"); } catch (e) { return errorBox($("estado-acceso"), "No se pudo contactar con el servidor."); }
      if (!r.ok) { sessionStorage.removeItem(TOKEN_KEY); return errorBox($("estado-acceso"), r.status === 401 ? "Token incorrecto." : mensajeError(r)); }
      sessionStorage.setItem(TOKEN_KEY, $("token").value);
      cfg = r.json;
      var sel = $("escenario"); sel.textContent = "";
      cfg.escenarios.forEach(function (e) { var o = document.createElement("option"); o.value = e; o.textContent = e; sel.appendChild(o); });
      cargarModelos();
      mostrar($("form"), true); mostrar($("consumo-ia"), true);
      $("entrar").textContent = "Conectado ✓";
    } finally { conectando = false; $("entrar").disabled = false; }
  }

  function cargarModelos() {
    var m = $("modelo"); m.textContent = "";
    var mock = document.createElement("option"); mock.value = "mock"; mock.textContent = "Mock (simulado, sin consumo)"; m.appendChild(mock);
    cfg.modelos.forEach(function (x) {
      var o = document.createElement("option"); o.value = x.id; o.disabled = !(cfg.real_habilitado && cfg.credenciales_configuradas);
      o.textContent = x.id + (x.rol ? " · " + x.rol : "") + " (REAL)"; m.appendChild(o);
    });
    m.value = "mock";                       // Mock siempre seleccionado al entrar
    var aviso = $("estado-real");
    if (!cfg.real_habilitado) { aviso.textContent = "Modo real deshabilitado en el servidor (AI_LAB_REAL_ENABLED). Solo Mock."; mostrar(aviso, true); }
    else if (!cfg.credenciales_configuradas) { aviso.textContent = "Falta OPENROUTER_API_KEY en el servidor. Solo Mock."; mostrar(aviso, true); }
    else mostrar(aviso, false);
    actualizarModo();
  }
  function esReal() { return $("modelo").value !== "mock"; }
  // Solo cambia la interfaz: NUNCA hace una llamada (ni al servidor ni a un proveedor).
  function actualizarModo() {
    var real = esReal();
    mostrar($("c-escenario"), !real); mostrar($("c-rol"), real);
    var b = $("b-cabecera"); b.textContent = real ? "REAL" : "SIMULADO"; b.className = "badge " + (real ? "real" : "mock");
    $("aviso-modo").textContent = real
      ? "Modo REAL: al pulsar Analizar se envía la foto procesada a OpenRouter (" + $("modelo").value + ") y CONSUME API."
      : "Modo Mock: los objetos que ves no salen de tu foto y no hay consumo real de IA. La foto se valida, se procesa en memoria y no se guarda.";
    if (!enviando) $("enviar").textContent = real ? "Analizar con IA REAL (consume API)" : "Analizar (simulado)";
  }

  function elegir(inp) {
    var f = inp.files && inp.files[0]; if (!f) return;
    archivo = f;
    resultados = {}; mostrar($("comparacion"), false);   // otra foto: los resultados anteriores ya no se comparan
    liberarPrevia();                       // libera el object URL de la foto anterior
    urlPrevia = URL.createObjectURL(f);
    var img = $("previa"); img.src = urlPrevia; mostrar(img, true);
    $("info-archivo").textContent = "";
    $("info-archivo").appendChild(txt("small", f.name + " · " + (f.size / 1024).toFixed(0) + " KB · " + (f.type || "tipo desconocido")));
    $("enviar").disabled = enviando;
    inp.value = ""; // permite volver a elegir el mismo archivo
  }

  function kv(dl, pares) {
    dl.textContent = "";
    pares.forEach(function (p) { dl.appendChild(txt("dt", p[0])); var dd = txt("dd", p[1] === null ? "null" : String(p[1])); if (p[1] === null) dd.className = "null"; dl.appendChild(dd); });
  }

  function pintar(j) {
    var res = j.resultado, simulado = j.meta.simulado;
    var b = $("b-modo"); b.textContent = simulado ? "SIMULADO" : "REAL"; b.className = "badge " + (simulado ? "mock" : "real");
    var p = j.procesamiento;
    kv($("proc"), p ? [["Formato original → final", p.formato_original + " → " + p.formato_final],
      ["Dimensiones antes", p.ancho_original + " × " + p.alto_original + " px"], ["Dimensiones después", p.ancho_final + " × " + p.alto_final + " px"],
      ["Tamaño antes", (p.bytes_originales / 1024).toFixed(0) + " KB"], ["Tamaño después", (p.bytes_finales / 1024).toFixed(0) + " KB"],
      ["Orientación EXIF corregida", p.orientacion_corregida ? "sí" : "no"], ["Redimensionada", p.redimensionada ? "sí" : "no"],
      ["Metadatos (EXIF/GPS) eliminados", p.metadatos_eliminados ? "sí" : "no"], ["Tiempo de procesamiento", p.tiempo_ms + " ms"]] : [["—", "sin datos"]]);
    var inc = $("incertidumbres"); inc.textContent = "";
    if (j.incertidumbres && j.incertidumbres.length) {
      inc.appendChild(txt("h2", "Incertidumbres (del modelo y de las reglas locales)", "sep"));
      j.incertidumbres.forEach(function (t) { inc.appendChild(txt("div", "• " + t)); });
    }
    if (j.incertidumbres_detalle && j.incertidumbres_detalle.length) {
      inc.appendChild(txt("h2", "Tipo de duda por objeto (AI-006)", "sep"));
      j.incertidumbres_detalle.forEach(function (d) { inc.appendChild(txt("div", "• " + d.objeto + " — " + d.tipo + " (" + (d.origen === "modelo" ? "modelo" : "regla local") + ")")); });
    }
    if (j.descartados && j.descartados.length) {
      inc.appendChild(txt("h2", "No contados como objetos propios (AI-006)", "sep"));
      var motivos = {elemento_estructural_o_fijo: "elemento estructural o instalación fija", reflejo: "reflejo", contenido_de_caja: "contenido de caja (ya cuenta la caja)", parte_de_mueble: "parte de un mueble"};
      j.descartados.forEach(function (d) { inc.appendChild(txt("div", "• " + d.nombre + " ×" + d.cantidad + " — " + (motivos[d.motivo] || d.motivo))); });
    }
    var total = res.objetos.reduce(function (s, o) { return s + o.cantidad; }, 0);
    kv($("resumen"), [["Estado", res.estado], ["Calidad de la foto", res.calidad], ["Motivo", res.motivo || "—"],
      ["Toma", res.intento + " de 2"], ["Grupo", res.grupo_id], ["Total de objetos", total],
      ["Foto recibida", j.imagen ? j.imagen.nombre + " (" + j.imagen.tipo_mime + ", " + j.imagen.tamano_bytes + " B)" : "—"]]);
    var tb = $("tabla").tBodies[0]; tb.textContent = "";
    res.objetos.forEach(function (o) {
      var tr = document.createElement("tr");
      tr.appendChild(txt("td", o.nombre)); tr.appendChild(txt("td", String(o.cantidad)));
      tr.appendChild(o.medidas_cm ? txt("td", o.medidas_cm.join(" × ")) : txt("td", "desconocido", "null"));
      var p = o.peso_unitario_kg;
      tr.appendChild(p ? txt("td", (p.min === null ? "?" : p.min) + " / " + p.estimado + " / " + (p.max === null ? "?" : p.max)) : txt("td", "desconocido (null)", "null"));
      tr.appendChild(txt("td", "medidas: " + o.origen_medidas + " · peso: " + o.origen_peso));
      tr.appendChild(o.requiere_revision ? txt("td", "Sí", "rev") : txt("td", "No"));
      tb.appendChild(tr);
    });
    var ac = $("acciones"); ac.textContent = "";
    if (!res.acciones_requeridas.length) ac.appendChild(txt("small", "Nada pendiente."));
    res.acciones_requeridas.forEach(function (a) {
      var d = document.createElement("div"); d.className = "banner";
      d.appendChild(txt("b", a.pregunta));
      d.appendChild(txt("div", "Tipo: " + a.tipo + " · objeto: " + (a.objeto_id || "—") + " · bloquea cotización: " + (a.bloquea_cotizacion ? "sí" : "no")));
      d.appendChild(txt("div", "Métodos permitidos: " + a.metodos_permitidos.join(", ")));
      ac.appendChild(d);
    });
    var c = j.consumo;
    kv($("consumo"), [["Proveedor API / modelo solicitado", c.proveedor + " / " + c.modelo], ["Modelo efectivo (devuelto)", fmtNull(c.modelo_devuelto)],
      ["Proveedor de inferencia", fmtNull(c.proveedor_inferencia)], ["Simulado", c.simulado],
      ["Tokens entrada", fmtNull(c.tokens_entrada)], ["Tokens salida (incluye razonamiento)", fmtNull(c.tokens_salida)],
      ["de ellos, razonamiento", fmtNull(c.tokens_razonamiento)], ["Tokens total", fmtNull(c.tokens_total)], ["Imágenes enviadas", c.imagenes],
      ["Costo reportado por OpenRouter (USD)", fmtNull(c.costo_reportado_usd)], ["Costo estimado (USD)", fmtNull(c.costo_estimado_usd)],
      ["Fuente del costo", fmtNull(c.costo_fuente)], ["Latencia (ms)", fmtNull(c.latencia_ms)], ["Estado", c.estado],
      ["request_id", c.request_id], ["generation_id", fmtNull(c.generation_id)], ["prompt", fmtNull(j.meta.prompt_version)]]);
    $("json").textContent = JSON.stringify(j, null, 2);
    mostrar($("resultado"), true);
    resultados[j.modelo_solicitado] = j; pintarComparacion();
    $("resultado").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function pintarComparacion() {
    var ids = Object.keys(resultados), t = $("tabla-comp"); t.textContent = "";
    mostrar($("comparacion"), ids.length > 1);
    if (ids.length < 2) return;
    var filas = [
      ["Modelo solicitado", function (j) { return j.modelo_solicitado; }],
      ["Modelo efectivo", function (j) { return fmtNull(j.consumo.modelo_devuelto) === null ? "—" : j.consumo.modelo_devuelto; }],
      ["Proveedor de inferencia", function (j) { return j.consumo.proveedor_inferencia || "—"; }],
      ["Calidad visual", function (j) { return j.resultado.calidad + (j.resultado.motivo ? " (" + j.resultado.motivo + ")" : ""); }],
      ["Objetos y cantidades", function (j) { return j.resultado.objetos.map(function (o) { return o.cantidad + " × " + o.nombre; }).join("; ") || "ninguno"; }],
      ["Incertidumbres", function (j) { return (j.incertidumbres || []).join("; ") || "—"; }],
      ["No contados (AI-006)", function (j) { return (j.descartados || []).map(function (d) { return d.nombre + " (" + d.motivo + ")"; }).join("; ") || "—"; }],
      ["Tokens (entrada / salida)", function (j) { return j.consumo.tokens_entrada + " / " + j.consumo.tokens_salida; }],
      ["Costo reportado (USD)", function (j) { return j.consumo.costo_reportado_usd === null ? "null" : j.consumo.costo_reportado_usd; }],
      ["Latencia (ms)", function (j) { return j.consumo.latencia_ms; }]
    ];
    var cab = document.createElement("tr"); cab.appendChild(txt("th", ""));
    ids.forEach(function (id) { cab.appendChild(txt("th", id)); });
    var th = document.createElement("thead"); th.appendChild(cab); t.appendChild(th);
    var tb = document.createElement("tbody");
    filas.forEach(function (f) {
      var tr = document.createElement("tr"); tr.appendChild(txt("td", f[0], "null"));
      ids.forEach(function (id) { var td = txt("td", String(f[1](resultados[id]))); td.style.whiteSpace = "normal"; tr.appendChild(td); });
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    // el JSON completo de cada ejecución queda disponible para contrastar
    var d = document.createElement("tr"); d.appendChild(txt("td", "JSON", "null"));
    ids.forEach(function (id) {
      var td = document.createElement("td"), det = document.createElement("details"); det.appendChild(txt("summary", "ver"));
      det.appendChild(txt("pre", JSON.stringify(resultados[id], null, 2))); td.appendChild(det); d.appendChild(td);
    });
    tb.appendChild(d);
  }

  async function enviar(ev) {
    ev.preventDefault();
    if (!archivo || enviando) return;      // guard: nunca dos análisis a la vez
    var real = esReal(), modelo = $("modelo").value;
    // El análisis real es una acción DELIBERADA: confirmación explícita antes de cada llamada.
    if (real && !window.confirm("Se enviará la foto procesada a OpenRouter (" + modelo + "). Esto CONSUME API y puede tener costo. ¿Continuar?")) return;
    enviando = true;
    errorBox($("error"), ""); mostrar($("resultado"), false);
    var fd = new FormData();
    fd.append("imagen", archivo, archivo.name);
    fd.append("cotizacion_id", $("cot").value.trim());
    fd.append("grupo_id", $("grupo").value.trim());
    fd.append("intento", $("intento").value);
    fd.append("modelo", modelo);
    fd.append("evidencia_id", $("evidencia").value.trim());
    if (real) { fd.append("rol", $("rol").value); fd.append("confirmar_real", "true"); }
    else fd.append("escenario", $("escenario").value);
    var btn = $("enviar"); btn.disabled = true; btn.textContent = "Analizando…";
    try {
      var r = await api("/analizar", { method: "POST", body: fd });
      if (r.ok) pintar(r.json); else errorBox($("error"), mensajeError(r) + (r.json && r.json.error && r.json.error.detalles ? (r.json.error.detalles.simulado ? "  [resultado simulado]" : "  [llamada real: revisa usage.jsonl]") : ""));
    } catch (e) { errorBox($("error"), "No se pudo contactar con el servidor."); }
    finally { enviando = false; actualizarModo(); btn.disabled = !archivo; }
  }

  // --- Consumo IA (AI-005): solo muestra lo que devuelve el servidor (solo textContent) ---
  function qs(extra) {
    var p = new URLSearchParams(extra || {});
    if ($("ci-desde").value) p.set("desde", $("ci-desde").value);
    if ($("ci-hasta").value) p.set("hasta", $("ci-hasta").value);
    p.set("periodo", $("ci-periodo").value);
    return p.toString();
  }
  function kv(dl, pares) { dl.textContent = ""; pares.forEach(function (p) { dl.appendChild(txt("dt", p[0])); dl.appendChild(txt("dd", p[1] === null || p[1] === undefined ? "desconocido" : String(p[1]))); }); }
  function tabla(t, cab, filas) {
    t.textContent = ""; var h = document.createElement("tr");
    cab.forEach(function (c) { h.appendChild(txt("th", c)); }); var th = document.createElement("thead"); th.appendChild(h); t.appendChild(th);
    var tb = document.createElement("tbody");
    filas.forEach(function (f) { var tr = document.createElement("tr"); f.forEach(function (c) { tr.appendChild(txt("td", c === null || c === undefined ? "—" : String(c))); }); tb.appendChild(tr); });
    t.appendChild(tb);
  }
  function pintarConsumo(d) {
    var r = d.resumen, c = r.costo, t = r.tokens, l = r.latencia_ms;
    kv($("ci-resumen"), [
      ["Intentos registrados", r.intentos_reservados], ["Análisis exitosos", r.analisis_exitosos],
      ["Fallidos / cancelados / desconocidos", r.intentos_fallidos + " / " + r.cancelaciones + " / " + r.resultados_desconocidos],
      ["Reservas pendientes (sin resultado)", r.reservas_pendientes], ["Reintentos técnicos", r.reintentos_tecnicos],
      ["Tokens (entrada / salida / total)", t.entrada + " / " + t.salida + " / " + t.total + " (razonamiento ya incluido en salida: " + t.razonamiento_incluido_en_salida + ")"],
      ["Costo conocido (USD)", c.conocido_usd + " (reportado " + c.reportado_usd + " + estimado " + c.estimado_usd + ")"],
      ["Intentos con costo desconocido", c.intentos_con_costo_desconocido + (c.costo_completo ? "" : " — el total solo suma los intentos con costo conocido")],
      ["Latencia prom. / p95 (ms)", (l.promedio === null ? "—" : l.promedio) + " / " + (l.p95 === null ? "—" : l.p95) + " (muestra " + l.muestra + ")"],
      ["Cotizaciones analizadas", r.cotizaciones_analizadas + " (de laboratorio: " + r.cotizaciones_de_laboratorio + ")"],
      ["Fotografías identificables", r.fotografias_identificables + " (intentos sin evidencia: " + r.intentos_sin_evidencia_id + ")"],
      ["Revisiones de la misma foto", r.revisiones_de_fotografia]]);
    tabla($("ci-modelos"), ["Modelo", "Intentos", "Éxitos", "Tokens", "Costo conocido", "Sin costo", "Lat. prom.", "p95", "Costo medio/análisis", "Muestra"],
      Object.keys(d.por_modelo).map(function (m) { var a = d.por_modelo[m]; return [m, a.intentos_reservados, a.analisis_exitosos, a.tokens.total, a.costo.conocido_usd, a.costo.intentos_con_costo_desconocido, a.latencia_ms.promedio, a.latencia_ms.p95, a.costo_medio_por_analisis_usd, a.muestra_costo]; }));
    tabla($("ci-periodos"), ["Periodo", "Intentos", "Éxitos", "Tokens", "Costo conocido", "Sin costo"],
      Object.keys(d.por_periodo).map(function (k) { var a = d.por_periodo[k]; return [k, a.intentos_reservados, a.analisis_exitosos, a.tokens.total, a.costo.conocido_usd, a.costo.intentos_con_costo_desconocido]; }));
    ["cp-modelo", "cp-modelo-rev"].forEach(function (id) {
      var sel = $(id), prev = sel.value; sel.textContent = "";
      var ms = Object.keys(d.por_modelo); (cfg && cfg.modelos ? cfg.modelos.map(function (m) { return m.id; }) : []).forEach(function (m) { if (ms.indexOf(m) < 0) ms.push(m); });
      ms.forEach(function (m) { var o = document.createElement("option"); o.value = m; o.textContent = m; sel.appendChild(o); });
      if (prev) sel.value = prev;
    });
  }
  async function verConsumo() {
    errorBox($("ci-error"), "");
    var r = await api("/consumo/estadisticas?" + qs());
    if (!r.ok) return errorBox($("ci-error"), mensajeError(r));
    pintarConsumo(r.json);
  }
  async function exportarCsv() {
    errorBox($("ci-error"), "");
    var r = await fetch("/consumo/estadisticas.csv?" + qs(), { headers: { "X-Lab-Token": $("token").value } });
    if (!r.ok) { var j = null; try { j = await r.json(); } catch (e) {} return errorBox($("ci-error"), mensajeError({ ok: false, status: r.status, json: j })); }
    var u = URL.createObjectURL(await r.blob()), a = document.createElement("a");
    a.href = u; a.download = "consumo-ia.csv"; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 1000);
  }
  async function calcularProyeccion() {
    errorBox($("cp-error"), ""); $("cp-avisos").textContent = ""; $("cp-resultado").textContent = "";
    var p = new URLSearchParams({ cotizaciones: $("cp-cot").value, fotos_por_cotizacion: $("cp-fotos").value, modelo: $("cp-modelo").value, revision_pct: $("cp-rev").value || "0" });
    if (Number($("cp-rev").value) > 0) p.set("modelo_revision", $("cp-modelo-rev").value);
    if ($("ci-desde").value) p.set("desde", $("ci-desde").value);
    if ($("ci-hasta").value) p.set("hasta", $("ci-hasta").value);
    var r = await api("/consumo/proyeccion?" + p.toString());
    if (!r.ok) return errorBox($("cp-error"), mensajeError(r));
    var d = r.json;
    $("cp-avisos").appendChild(txt("div", d.supuesto, "banner"));
    var ms = Object.keys(d.modelos || {});
    if (ms.length) {
      var tb = document.createElement("table"); $("cp-avisos").appendChild(tb);
      tabla(tb, ["Modelo", "Exitosos", "Costo conocido", "Costo desconocido", "Cobertura %", "Reportados", "Estimados", "Costo medio/llamada"],
        ms.map(function (m) { var x = d.modelos[m]; return [m, x.analisis_exitosos, x.exitosos_con_costo_conocido, x.exitosos_con_costo_desconocido, x.cobertura_costos_pct, x.costos_reportados, x.costos_estimados, x.costo_medio_por_llamada_exitosa_usd]; }));
    }
    d.avisos.forEach(function (a) { $("cp-avisos").appendChild(txt("div", a, "banner")); });
    if (!d.disponible) return;
    var q = d.proyeccion;
    kv($("cp-resultado"), [["Tipo", "PROYECCIÓN HIPOTÉTICA (no es consumo real)"], ["Costo promedio observado por llamada exitosa (USD)", q.costo_promedio_por_llamada_exitosa_usd], ["Costo proyectado por fotografía (USD)", q.costo_por_fotografia_usd],
      ["Costo por cotización (USD)", q.costo_por_cotizacion_usd], ["Costo total proyectado (USD)", q.costo_total_usd], ["Costo adicional de revisiones (USD)", q.costo_adicional_revisiones_usd]]);
  }
  $("ci-ver").addEventListener("click", verConsumo);
  $("ci-csv").addEventListener("click", exportarCsv);
  $("cp-calc").addEventListener("click", calcularProyeccion);

  $("entrar").addEventListener("click", conectar);
  $("token").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); conectar(); } });
  $("b-camara").addEventListener("click", function () { $("f-camara").click(); });
  $("b-galeria").addEventListener("click", function () { $("f-galeria").click(); });
  $("f-camara").addEventListener("change", function () { elegir(this); });
  $("f-galeria").addEventListener("change", function () { elegir(this); });
  $("form").addEventListener("submit", enviar);
  $("modelo").addEventListener("change", actualizarModo);   // solo cambia la interfaz; no llama a nada
  // Al abandonar o cerrar la página se libera la vista previa (pagehide cubre también el caché de páginas del móvil).
  window.addEventListener("pagehide", liberarPrevia);

  var guardado = sessionStorage.getItem(TOKEN_KEY);
  if (guardado) { $("token").value = guardado; conectar(); }
})();
