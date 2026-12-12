(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var archivo = null, urlPrevia = null, TOKEN_KEY = "ai_lab_token";
  // Configuración del servidor (modelos autorizados, modo real) y resultados de la foto actual, SOLO en memoria
  // (para comparar modelos). Nunca se guardan en sessionStorage/localStorage ni en disco.
  var cfg = null, resultados = {};
  // Guards contra peticiones simultáneas: una sola conexión y un solo análisis en curso.
  var conectando = false, enviando = false;
  // AI-007: estado del grupo (JSON que devuelve el servidor; el servidor NO guarda nada) y acción a la que responde la próxima foto.
  var estadoGrupo = null, accionFoto = null, gruposRestantes = 2;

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
  // COR-009.1: el modo grupo es solo Mock (el servidor también lo exige y rechaza lo contrario con 403).
  function esReal() { return !modoGrupo() && $("modelo").value !== "mock"; }
  // Solo cambia la interfaz: NUNCA hace una llamada (ni al servidor ni a un proveedor).
  function actualizarModo() {
    var real = esReal();
    mostrar($("c-escenario"), !real); mostrar($("c-rol"), real);
    var b = $("b-cabecera"); b.textContent = (modoGrupo() ? "MODO GRUPO · " : "") + (real ? "REAL" : "SIMULADO"); b.className = "badge " + (real ? "real" : "mock");
    $("aviso-modo").textContent = modoGrupo()
      ? "MODO GRUPO ACTIVO (solo Mock hasta AI-009): hasta 2 fotos por grupo, preguntas, comparación e inventario consolidado. Los objetos NO salen de tu foto y no hay consumo real. Para un análisis real desmarca «Modo grupo»."
      : real
      ? "Modo REAL: al pulsar Analizar se envía la foto procesada a OpenRouter (" + $("modelo").value + ") y CONSUME API."
      : "Modo individual (Mock): una sola foto, SIN preguntas de grupo ni segunda foto (para probarlas activa «Modo grupo»). Los objetos que ves no salen de tu foto y no hay consumo real de IA. La foto se valida, se procesa en memoria y no se guarda.";
    if (!enviando) $("enviar").textContent = (modoGrupo() ? "Grupo: analizar la siguiente foto " : "Analizar ") + (real ? "con IA REAL (consume API)" : "(simulado)");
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
    actualizarBoton();
    inp.value = ""; // permite volver a elegir el mismo archivo
  }

  function kv(dl, pares) {
    dl.textContent = "";
    pares.forEach(function (p) { dl.appendChild(txt("dt", p[0])); var dd = txt("dd", p[1] === null ? "null" : String(p[1])); if (p[1] === null) dd.className = "null"; dl.appendChild(dd); });
  }

  function modoGrupo() { return $("modo-grupo").checked; }
  function sinFotosEnGrupo() { return modoGrupo() && estadoGrupo !== null && gruposRestantes <= 0; }

  function pintarGrupo(g, simulado) {
    estadoGrupo = g.estado_grupo; gruposRestantes = g.fotos_restantes;
    var r = g.resultado, b = $("g-badge"); b.textContent = simulado ? "SIMULADO" : "REAL"; b.className = "badge " + (simulado ? "mock" : "real");
    kv($("g-resumen"), [["Estado resultante", r.estado], ["Calidad de la evidencia", g.nivel_evidencia || "—"],
      ["Calidad (contrato)", r.calidad + (r.motivo ? " — " + r.motivo : "")], ["Fotografías usadas", g.fotos_usadas + " de 2"],
      ["Fotografías restantes", g.fotos_restantes], ["Reintentos técnicos (no consumen fotografía)", g.reintentos_tecnicos],
      ["Motivo de revisión manual", g.motivo_revision || "—"], ["Objetos en el inventario", r.objetos.length],
      ["Total de unidades", r.objetos.reduce(function (s, o) { return s + o.cantidad; }, 0)]]);
    // preguntas con su control de respuesta
    var ac = $("g-acciones"); ac.textContent = "";
    if (!r.acciones_requeridas.length) ac.appendChild(txt("small", "Nada pendiente."));
    r.acciones_requeridas.forEach(function (a) {
      var d = document.createElement("div"); d.className = "banner";
      d.appendChild(txt("b", a.pregunta));
      d.appendChild(txt("div", a.id + " · " + a.tipo + " · objeto: " + (a.objeto_id || "—") + " · bloquea cotización: " + (a.bloquea_cotizacion ? "sí" : "no") + " · métodos: " + a.metodos_permitidos.join(", ")));
      var fila = document.createElement("div"); fila.className = "row row2 gap-top";
      var txtIn = null, pesoIn = null;
      if (a.metodos_permitidos.indexOf("descripcion") >= 0) {
        txtIn = document.createElement("input"); txtIn.type = "text"; txtIn.maxLength = 1000; txtIn.placeholder = "Tu respuesta";
        txtIn.setAttribute("aria-label", "Respuesta a: " + a.pregunta); fila.appendChild(txtIn);
        var bt = txt("button", "Responder con texto"); bt.type = "button"; bt.className = "sec";
        bt.addEventListener("click", function () { responderGrupo(a.id, "descripcion", txtIn.value, null); }); fila.appendChild(bt);
      }
      if (a.metodos_permitidos.indexOf("peso_manual") >= 0) {
        pesoIn = document.createElement("input"); pesoIn.type = "number"; pesoIn.min = "0.01"; pesoIn.max = "5000"; pesoIn.step = "any"; pesoIn.placeholder = "kg por unidad";
        pesoIn.setAttribute("aria-label", "Peso por unidad (kg)"); fila.appendChild(pesoIn);
        var bp = txt("button", "Responder con peso"); bp.type = "button"; bp.className = "sec";
        bp.addEventListener("click", function () { responderGrupo(a.id, "peso_manual", null, pesoIn.value === "" ? null : Number(pesoIn.value)); }); fila.appendChild(bp);
      }
      if (a.metodos_permitidos.indexOf("desconocido") >= 0) {
        var bd = txt("button", "No lo sé / desconocido"); bd.type = "button"; bd.className = "sec";
        bd.addEventListener("click", function () { responderGrupo(a.id, "desconocido", null, null); }); fila.appendChild(bd);
      }
      if (a.metodos_permitidos.indexOf("fotografia") >= 0 && g.fotos_restantes > 0) {
        var bf = txt("button", "Responder con otra fotografía"); bf.type = "button"; bf.className = "sec";
        bf.addEventListener("click", function () { accionFoto = a.id; errorBox($("g-error"), "La próxima foto que analices responderá a «" + a.id + "». Elígela arriba y pulsa Analizar."); }); fila.appendChild(bf);
      }
      d.appendChild(fila); ac.appendChild(d);
    });
    // inventario consolidado
    var tb = $("g-tabla").tBodies[0]; tb.textContent = "";
    r.objetos.forEach(function (o) {
      var tr = document.createElement("tr"), p = o.peso_unitario_kg;
      tr.appendChild(txt("td", o.id + " · " + o.nombre)); tr.appendChild(txt("td", String(o.cantidad)));
      tr.appendChild(o.contenido ? txt("td", o.contenido) : txt("td", "desconocido", "null"));
      tr.appendChild(p ? txt("td", String(p.estimado)) : txt("td", "desconocido (null)", "null")); tr.appendChild(txt("td", o.origen_peso));
      tr.appendChild(o.requiere_revision ? txt("td", "Sí", "rev") : txt("td", "No")); tb.appendChild(tr);
    });
    // primera vs segunda evidencia
    var tc = $("g-comp").tBodies[0]; tc.textContent = "";
    var nombresRes = { coincide: "coincide (se cuenta una vez)", solo_primera: "solo en la 1.ª (se conserva)", solo_segunda: "solo en la 2.ª (se añade)",
      cantidad_distinta: "cantidad distinta (no se suma)", variante_a_confirmar: "posible duplicado (a confirmar)" };
    if (!g.comparacion.length) { var v = document.createElement("tr"); v.appendChild(txt("td", "Aún no hay segunda fotografía para comparar.", "null")); tc.appendChild(v); }
    g.comparacion.forEach(function (c) {
      var tr = document.createElement("tr"); tr.appendChild(txt("td", c.objeto));
      tr.appendChild(txt("td", c.primera === null ? "—" : String(c.primera))); tr.appendChild(txt("td", c.segunda === null ? "—" : String(c.segunda)));
      tr.appendChild(txt("td", String(c.consolidado))); tr.appendChild(txt("td", nombresRes[c.resultado] || c.resultado)); tr.appendChild(txt("td", c.accion_id || "—")); tc.appendChild(tr);
    });
    var tt = $("g-tomas").tBodies[0]; tt.textContent = "";
    estadoGrupo.tomas.forEach(function (t) {
      var tr = document.createElement("tr");
      [String(t.numero), t.nivel, t.calidad, String(t.objetos_reconocidos), t.modelo || "—", t.simulado === null ? "—" : (t.simulado ? "simulado" : "REAL"), t.motivo || "—"]
        .forEach(function (x) { tr.appendChild(txt("td", x)); }); tt.appendChild(tr);
    });
    var h = $("g-historial"); h.textContent = "";
    if (!estadoGrupo.respuestas.length && !estadoGrupo.notas.length) h.appendChild(txt("small", "Sin respuestas ni notas todavía."));
    estadoGrupo.respuestas.forEach(function (x) { h.appendChild(txt("div", "• " + x.accion_id + " (" + x.tipo + ", " + x.metodo + "): " + x.efecto)); });
    estadoGrupo.notas.forEach(function (n) { h.appendChild(txt("div", "• Nota: " + n)); });
    $("g-json").textContent = JSON.stringify(g, null, 2);
    alertaGrupo(g, simulado);
    mostrar($("grupo"), true); actualizarBoton();
  }

  async function responderGrupo(accionId, metodo, descripcion, peso) {
    if (enviando || !estadoGrupo) return;
    enviando = true; errorBox($("g-error"), "");
    try {
      var cuerpo = { estado: estadoGrupo, accion_id: accionId, metodo: metodo };
      if (descripcion !== null) cuerpo.descripcion = descripcion;
      if (peso !== null) cuerpo.peso_unitario_kg = peso;
      var r = await api("/grupo/responder", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) });
      if (r.ok) pintarGrupo(r.json, !esReal()); else errorBox($("g-error"), mensajeError(r));
    } catch (e) { errorBox($("g-error"), "No se pudo contactar con el servidor."); }
    finally { enviando = false; actualizarBoton(); }
  }

  // Un fallo técnico del proveedor NO consume fotografía: se registra en el estado del grupo (máx. 3 seguidos → failed).
  async function registrarFalloGrupo(codigo) {
    var cuerpo = estadoGrupo ? { estado: estadoGrupo, codigo: codigo } : { cotizacion_id: $("cot").value.trim(), grupo_id: $("grupo").value.trim(), codigo: codigo };
    var r = await api("/grupo/fallo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) });
    if (r.ok) pintarGrupo(r.json, !esReal());
  }

  function nuevoGrupo() {
    estadoGrupo = null; accionFoto = null; gruposRestantes = 2; mostrar($("grupo"), false); errorBox($("g-error"), ""); actualizarBoton();
  }
  function actualizarBoton() {
    var b = $("enviar"), grupo = modoGrupo();
    $("intento").disabled = grupo;         // en modo grupo el número de toma lo decide el servidor
    $("modelo").disabled = grupo; if (grupo) $("modelo").value = "mock";
    // Contador SIEMPRE visible en modo grupo: los números los entrega el servidor (esto solo los muestra)
    var cont = $("g-contador"), max = cfg ? cfg.max_fotos_por_grupo : 2;
    mostrar(cont, grupo);
    if (grupo) {
      var usadas = estadoGrupo ? estadoGrupo.tomas.length : 0;
      cont.textContent = "MODO GRUPO activo (solo Mock) · Fotografías usadas: " + usadas + " de " + max + " · Restantes: " + (estadoGrupo ? gruposRestantes : max);
    }
    var agotado = sinFotosEnGrupo();
    mostrar($("g-limite"), agotado); mostrar($("g-tercera"), agotado && !!archivo);
    if (agotado) $("g-limite").textContent = "Análisis adicional deshabilitado: este grupo ya usó sus " + max + " fotografías (máximo del MVP; nunca se pide una tercera). "
      + "Responde las preguntas pendientes, o pulsa «Nuevo grupo» para empezar otro. Para ver el rechazo del servidor, elige una imagen y pulsa «Probar el rechazo de una 3.ª foto».";
    if (enviando) return;
    b.disabled = !archivo || agotado;
  }

  // Alerta del grupo: solo REPRESENTA lo que decidió el agente (estado, nivel de evidencia, motivo y preguntas); no calcula nada.
  function alerta(el, nivel, titulo, detalle) {
    var d = document.createElement("div"); d.className = nivel === "err" ? "err" : "banner"; d.appendChild(txt("b", titulo));
    if (detalle) d.appendChild(txt("div", detalle));
    el.appendChild(d);
  }
  function alertaGrupo(g, simulado) {
    var el = $("g-alerta"); el.textContent = "";
    var r = g.resultado, foto = null, bloqueantes = [];
    r.acciones_requeridas.forEach(function (a) { if (a.tipo === "otra_fotografia") foto = a; if (a.bloquea_cotizacion && a.tipo !== "otra_fotografia") bloqueantes.push(a.pregunta); });
    var origen = simulado ? "RESPUESTA SIMULADA (Mock) · " : "RESPUESTA REAL · ";
    if (r.estado === "manual_review") alerta(el, "err", origen + "REVISIÓN MANUAL: este grupo lo revisa una persona del equipo", g.motivo_revision || r.motivo);
    else if (r.estado === "failed") alerta(el, "err", origen + "FALLO TÉCNICO (no consumió ninguna fotografía)", r.motivo);
    if (g.nivel_evidencia === "insuficiente_visual") alerta(el, "err", origen + "Fotografía insuficiente (borrosa, oscura o ilegible)", (r.motivo || "") + (foto ? " → " + foto.pregunta : ""));
    else if (g.nivel_evidencia === "insuficiente_semantica") alerta(el, "err", origen + "Fotografía clara, pero no se reconoció ningún objeto transportable (insuficiencia semántica)", (r.motivo || "") + (foto ? " → " + foto.pregunta : ""));
    else if (g.nivel_evidencia === "incompleta") alerta(el, "info", origen + "La fotografía es buena (NO hay que repetirla), pero falta información",
      bloqueantes.length ? "Responde: " + bloqueantes.join(" · ") : "Revisa las preguntas pendientes (no bloquean).");
    else if (g.nivel_evidencia === "suficiente") alerta(el, "info", origen + "Evidencia suficiente", "Confirma el inventario consolidado.");
    var notas = estadoGrupo ? estadoGrupo.notas : [];
    if (notas.length) alerta(el, "info", "Nota del agente", notas[notas.length - 1]);
    alerta(el, "info", "Fotografías usadas: " + g.fotos_usadas + " de " + (g.fotos_usadas + g.fotos_restantes) + " · restantes: " + g.fotos_restantes,
      g.fotos_restantes === 0 ? "Ya no se admiten más fotografías en este grupo (la tercera se rechaza)." : "");
  }
  // Modo individual: la misma foto, sin lógica de grupo. Solo se destaca lo que el agente ya devolvió.
  function alertaToma(j) {
    var el = $("alerta-toma"); el.textContent = "";
    var res = j.resultado, simulado = j.meta.simulado, origen = simulado ? "SIMULADA · " : "REAL · ";
    var contenido = res.acciones_requeridas.filter(function (a) { return a.tipo === "confirmar_contenido"; })[0];
    if (res.calidad === "repetir") alerta(el, "err", origen + "Calidad insuficiente: el agente pide repetir la fotografía", res.motivo);
    else if (!res.objetos.length) alerta(el, "err", origen + "Fotografía clara, pero no se reconoció ningún objeto (insuficiencia semántica)", res.motivo || "No hay objetos para el inventario.");
    else if (contenido) alerta(el, "info", origen + "La fotografía es buena (calidad ok); falta información, no calidad", contenido.pregunta);
    if (!modoGrupo()) alerta(el, "info", "Modo individual", "Aquí no hay segunda foto ni cuenta de fotografías por grupo; para probarlo activa «Modo grupo» (Mock).");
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
    alertaToma(j);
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

  async function enviar(ev, forzar) {
    if (ev) ev.preventDefault();
    if (!archivo || enviando) return;      // guard: nunca dos análisis a la vez
    var real = esReal(), modelo = $("modelo").value;
    // El análisis real es una acción DELIBERADA: confirmación explícita antes de cada llamada.
    if (real && !window.confirm("Se enviará la foto procesada a OpenRouter (" + modelo + "). Esto CONSUME API y puede tener costo. ¿Continuar?")) return;
    enviando = true;
    errorBox($("error"), ""); mostrar($("resultado"), false);
    var grupoModo = modoGrupo();
    if (grupoModo && sinFotosEnGrupo() && !forzar) { enviando = false; return errorBox($("error"), "Este grupo ya usó sus 2 fotografías: responde las preguntas o pulsa «Nuevo grupo»."); }
    var fd = new FormData();
    fd.append("imagen", archivo, archivo.name);
    fd.append("cotizacion_id", $("cot").value.trim());
    fd.append("grupo_id", $("grupo").value.trim());
    if (!grupoModo) fd.append("intento", $("intento").value);
    else {
      if (estadoGrupo) fd.append("estado", JSON.stringify(estadoGrupo));
      if (accionFoto) fd.append("accion_id", accionFoto);
    }
    fd.append("modelo", modelo);
    fd.append("evidencia_id", $("evidencia").value.trim());
    if (real) { fd.append("rol", $("rol").value); fd.append("confirmar_real", "true"); }
    else fd.append("escenario", $("escenario").value);
    var btn = $("enviar"); btn.disabled = true; btn.textContent = "Analizando…";
    try {
      var r = await api(grupoModo ? "/grupo/analizar" : "/analizar", { method: "POST", body: fd });
      if (r.ok && grupoModo) { pintar(r.json.toma); pintarGrupo(r.json.grupo, r.json.toma.meta.simulado); accionFoto = null; }
      else if (r.ok) pintar(r.json);
      else if (grupoModo && r.json && r.json.error && /^proveedor_/.test(r.json.error.codigo)) {
        errorBox($("error"), mensajeError(r) + " — fallo técnico: no consumió fotografía.");
        try { await registrarFalloGrupo(r.json.error.codigo); } catch (e2) { /* el aviso principal ya se mostró */ }
      } else errorBox($("error"), mensajeError(r) + (r.json && r.json.error && r.json.error.detalles ? (r.json.error.detalles.simulado ? "  [resultado simulado]" : "  [llamada real: revisa usage.jsonl]") : ""));
    } catch (e) { errorBox($("error"), "No se pudo contactar con el servidor."); }
    finally { enviando = false; actualizarModo(); actualizarBoton(); }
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
  $("modo-grupo").addEventListener("change", function () { actualizarModo(); actualizarBoton(); });
  $("g-nuevo").addEventListener("click", nuevoGrupo);
  $("g-tercera").addEventListener("click", function () { enviar(null, true); });
  $("modelo").addEventListener("change", actualizarModo);   // solo cambia la interfaz; no llama a nada
  // Al abandonar o cerrar la página se libera la vista previa (pagehide cubre también el caché de páginas del móvil).
  window.addEventListener("pagehide", liberarPrevia);

  var guardado = sessionStorage.getItem(TOKEN_KEY);
  if (guardado) { $("token").value = guardado; conectar(); }
})();
