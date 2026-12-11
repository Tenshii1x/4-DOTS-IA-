(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var archivo = null, urlPrevia = null, TOKEN_KEY = "ai_lab_token";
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
      var sel = $("escenario"); sel.textContent = "";
      r.json.escenarios.forEach(function (e) { var o = document.createElement("option"); o.value = e; o.textContent = e; sel.appendChild(o); });
      mostrar($("form"), true);
      $("entrar").textContent = "Conectado ✓";
    } finally { conectando = false; $("entrar").disabled = false; }
  }

  function elegir(inp) {
    var f = inp.files && inp.files[0]; if (!f) return;
    archivo = f;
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
    kv($("consumo"), [["Proveedor / modelo", c.proveedor + " / " + c.modelo], ["Simulado", c.simulado], ["Tokens entrada", fmtNull(c.tokens_entrada)],
      ["Tokens salida", fmtNull(c.tokens_salida)], ["Imágenes procesadas", c.imagenes], ["Costo estimado (USD)", fmtNull(c.costo_estimado_usd)],
      ["Latencia (ms)", fmtNull(c.latencia_ms)], ["Estado", c.estado], ["request_id", c.request_id]]);
    $("json").textContent = JSON.stringify(j, null, 2);
    mostrar($("resultado"), true);
    $("resultado").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function enviar(ev) {
    ev.preventDefault();
    if (!archivo || enviando) return;      // guard: nunca dos análisis a la vez
    enviando = true;
    errorBox($("error"), ""); mostrar($("resultado"), false);
    var fd = new FormData();
    fd.append("imagen", archivo, archivo.name);
    fd.append("cotizacion_id", $("cot").value.trim());
    fd.append("grupo_id", $("grupo").value.trim());
    fd.append("intento", $("intento").value);
    fd.append("escenario", $("escenario").value);
    var btn = $("enviar"); btn.disabled = true; btn.textContent = "Analizando…";
    try {
      var r = await api("/analizar", { method: "POST", body: fd });
      if (r.ok) pintar(r.json); else errorBox($("error"), mensajeError(r) + (r.json && r.json.error && r.json.error.detalles ? "  [resultado simulado]" : ""));
    } catch (e) { errorBox($("error"), "No se pudo contactar con el servidor."); }
    finally { enviando = false; btn.textContent = "Analizar (simulado)"; btn.disabled = !archivo; }
  }

  $("entrar").addEventListener("click", conectar);
  $("token").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); conectar(); } });
  $("b-camara").addEventListener("click", function () { $("f-camara").click(); });
  $("b-galeria").addEventListener("click", function () { $("f-galeria").click(); });
  $("f-camara").addEventListener("change", function () { elegir(this); });
  $("f-galeria").addEventListener("change", function () { elegir(this); });
  $("form").addEventListener("submit", enviar);
  // Al abandonar o cerrar la página se libera la vista previa (pagehide cubre también el caché de páginas del móvil).
  window.addEventListener("pagehide", liberarPrevia);

  var guardado = sessionStorage.getItem(TOKEN_KEY);
  if (guardado) { $("token").value = guardado; conectar(); }
})();
