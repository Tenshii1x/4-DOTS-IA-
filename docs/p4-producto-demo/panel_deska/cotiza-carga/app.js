// Panel de Deska «Cotiza Carga»: acciones para el agente + vista para la persona.
const C = window.CALCULO;
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const dinero = (r) => `US$ ${r.precio_min}–${r.precio_max}`;

async function leerCasos() { return (await deska.storage.get('cotizaciones')) ?? []; }

function pintarResultado(r, titulo = 'Última cotización') {
  if (deska.place === 'connector') return;
  $('#resultado').innerHTML = `
    <h2>${esc(titulo)}</h2>
    <div class="precio">${esc(dinero(r))}</div>
    <div class="fila"><span>Vehículo</span><b>${esc(r.vehiculo)}</b></div>
    <div class="fila"><span>Ayudantes</span><b>${r.ayudantes}</b></div>
    <div class="fila"><span>Volumen</span><b>${r.volumen_m3} m³</b></div>
    <div class="fila"><span>Peso</span><b>${r.peso_kg} kg</b></div>
    ${r.detalle?.length ? `<p class="obj">${r.detalle.map((d) => `${d.cantidad}× ${esc(d.nombre)}`).join(' · ')}</p>` : ''}
    ${r.no_reconocidos?.length ? `<p class="aviso">Sin catálogo: ${r.no_reconocidos.map(esc).join(', ')}</p>` : ''}
    <p class="nota">${esc(r.nota)}</p>`;
}

async function pintarCasos() {
  if (deska.place === 'connector') return;
  const casos = await leerCasos();
  $('#casos').innerHTML = casos.length
    ? casos.slice(0, 20).map((c) => `<li><b>${esc(c.codigo)}</b> · ${esc(c.cliente)}<br><small>${esc(c.vehiculo)} · ${esc(c.precio)}</small></li>`).join('')
    : '<li class="vacio">Todavía no hay cotizaciones guardadas. Pídele a tu agente: «cotiza mi mudanza: 1 sofá, 1 cama, 10 cajas».</li>';
}

async function nuevoCodigo() {
  const hoy = new Date();
  const f = `${hoy.getFullYear()}${String(hoy.getMonth() + 1).padStart(2, '0')}${String(hoy.getDate()).padStart(2, '0')}`;
  const n = ((await deska.storage.get('contador')) ?? 0) + 1;
  await deska.storage.set('contador', n);
  return `CC-${f}-${String(n).padStart(3, '0')}`;
}

const R = window.RECORRIDO;
let pasoActual = 0;
function mostrarVista(v) {
  if (deska.place === 'connector') return;
  $('#vista-recorrido').hidden = v !== 'recorrido';
  $('#vista-cotizar').hidden = v !== 'cotizar';
  $('#tab-recorrido').setAttribute('aria-selected', String(v === 'recorrido'));
  $('#tab-cotizar').setAttribute('aria-selected', String(v === 'cotizar'));
}
function pintarPaso(i) {
  if (deska.place === 'connector') return;
  pasoActual = Math.max(0, Math.min(R.pasos.length - 1, i));
  const p = R.pasos[pasoActual];
  $('#r-img').src = p.img; $('#r-img').alt = p.titulo;
  $('#r-num').textContent = `Paso ${pasoActual + 1} de ${R.pasos.length}`;
  $('#r-titulo').textContent = p.titulo; $('#r-texto').textContent = p.texto;
  $('#r-ant').disabled = pasoActual === 0; $('#r-sig').disabled = pasoActual === R.pasos.length - 1;
}
const textoResultado = () => `${R.resultado.objetos} → ${R.resultado.volumen_m3} m³, ${R.resultado.peso_kg} kg, ${R.resultado.vehiculo}, ${R.resultado.ayudantes} ayudantes, ${R.resultado.precio}`;

function sinDetalle(r) { const { detalle, ...resto } = r; return resto; }

deska.on('agent.action', async ({ callId, action, input }) => {
  try {
    if (action === 'buscar_objeto') {
      const encontrados = C.buscar(input.texto, 5).map((i) => ({ codigo: i.c, nombre: i.n, medidas_cm: i.m.join(' × '), peso_kg: i.p }));
      await deska.agent.respond(callId, { encontrados });
    } else if (action === 'cotizar') {
      const r = C.cotizar(input);
      mostrarVista('cotizar');
      pintarResultado(r);
      await deska.agent.respond(callId, sinDetalle(r));
    } else if (action === 'guardar_cotizacion') {
      const r = C.cotizar(input);
      if (!r.detalle.length) { await deska.agent.respond(callId, { ok: false, error: 'invalid' }); return; }
      const codigo = await nuevoCodigo();
      const casos = await leerCasos();
      casos.unshift({ codigo, cliente: input.cliente, vehiculo: r.vehiculo, precio: dinero(r), fecha: new Date().toISOString().slice(0, 16).replace('T', ' '), resultado: r });
      await deska.storage.set('cotizaciones', casos.slice(0, 50));
      pintarResultado(r, `Guardada · ${codigo}`);
      await pintarCasos();
      await deska.agent.respond(callId, { ok: true, revision: codigo });
    } else if (action === 'ver_recorrido') {
      mostrarVista('recorrido');
      pintarPaso((input?.paso || 1) - 1);
      await deska.agent.respond(callId, { caso: R.caso, app: R.app, resultado: textoResultado(), pasos: R.pasos.map((p, i) => `${i + 1}. ${p.titulo}: ${p.texto}`) });
    } else if (action === 'listar_cotizaciones') {
      const casos = (await leerCasos()).slice(0, 20).map(({ codigo, cliente, vehiculo, precio, fecha }) => ({ codigo, cliente, vehiculo, precio, fecha }));
      await deska.agent.respond(callId, { cotizaciones: casos });
    } else {
      await deska.agent.respond(callId, { ok: false, error: 'invalid' });
    }
  } catch (e) {
    console.error(e);
    await deska.agent.respond(callId, action === 'guardar_cotizacion' ? { ok: false, error: 'failed' } : {});
  }
});

deska.on('storage', () => pintarCasos());

await deska.ready();
if (deska.place !== 'connector') {
  deska.setTitle?.('Cotiza Carga');
  $('#tab-cotizar').addEventListener('click', () => mostrarVista('cotizar'));
  $('#tab-recorrido').addEventListener('click', () => { mostrarVista('recorrido'); pintarPaso(pasoActual); });
  $('#r-ant').addEventListener('click', () => pintarPaso(pasoActual - 1));
  $('#r-sig').addEventListener('click', () => pintarPaso(pasoActual + 1));
  $('#r-res').textContent = textoResultado();
  pintarPaso(0);
  $('#form').addEventListener('submit', (e) => {
    e.preventDefault();
    const objetos = $('#lista').value.split(/[,\n]/).map((t) => t.trim()).filter(Boolean).map((t) => {
      const m = t.match(/^(\d+)\s*(?:x|×)?\s*(.+)$/i);
      return m ? { nombre: m[2], cantidad: Number(m[1]) } : { nombre: t, cantidad: 1 };
    });
    pintarResultado(C.cotizar({ objetos, km: Number($('#km').value) || 12, piso_sin_ascensor: $('#piso').checked }), 'Cotización rápida');
  });
  await pintarCasos();
}
