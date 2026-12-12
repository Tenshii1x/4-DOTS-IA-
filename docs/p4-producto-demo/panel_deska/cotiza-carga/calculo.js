// Cálculo de Cotiza Carga (misma fórmula de referencia que el backend: CT-005).
// Funciona en el navegador (window.CALCULO) y en Node (module.exports) para las pruebas.
(function (raiz) {
  const VACIAS = new Set(['de', 'del', 'la', 'el', 'los', 'las', 'con', 'para', 'un', 'una', 'mi', 'mis']);
  const norm = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim().split(' ').filter((w) => !VACIAS.has(w)).join(' ');
  const sinPlural = (s) => s.split(' ').map((w) => (w.length > 3 && w.endsWith('es') ? w.slice(0, -2) : w.length > 3 && w.endsWith('s') ? w.slice(0, -1) : w)).join(' ');

  function crear(D) {
    const idx = D.catalogo.map((i) => ({ i, claves: [i.c, i.n, ...i.s].map(norm).map(sinPlural) }));
    const VEH = D.vehiculos.slice().sort((a, b) => a.o - b.o);
    const TAR = D.tarifa;

    function buscar(texto, max = 5) {
      const q = sinPlural(norm(texto));
      if (!q) return [];
      const exactos = idx.filter((x) => x.claves.includes(q));
      if (exactos.length) return exactos.slice(0, max).map((x) => x.i);
      const parciales = idx
        .map((x) => ({ x, p: Math.max(...x.claves.map((k) => (k.includes(q) ? q.length / k.length : q.includes(k) ? k.length / q.length * 0.9 : 0))) }))
        .filter((r) => r.p > 0.3)
        .sort((a, b) => b.p - a.p);
      return parciales.slice(0, max).map((r) => r.x.i);
    }

    function cotizar({ objetos = [], km = 12, piso_sin_ascensor = false, acceso = 'normal' } = {}) {
      let cm3 = 0, kg = 0;
      const detalle = [], no_reconocidos = [];
      for (const o of objetos) {
        const hit = buscar(o.nombre, 1)[0];
        const cant = Math.max(1, Math.round(o.cantidad || 1));
        if (!hit) { no_reconocidos.push(o.nombre); continue; }
        const [l, a, h] = hit.m;
        cm3 += l * a * h * cant;
        kg += hit.p * cant;
        detalle.push({ nombre: hit.n, cantidad: cant });
      }
      const m3 = cm3 / 1e6;
      const vol = m3 * (1 + TAR.margen_volumen);
      const v = VEH.find((x) => x.m3 >= vol && x.kg >= kg) || VEH[VEH.length - 1];
      const ayud = v.ay;
      let base = v.base + km * v.km + ayud * TAR.costo_ayudante + (piso_sin_ascensor ? TAR.costo_piso_sin_elevador : 0) + kg * TAR.tarifa_kg;
      base *= TAR.factor_servicio * (TAR.factores_acceso[acceso] || 1);
      const r = TAR.redondeo, red = (x) => Math.round(x / r) * r;
      return {
        volumen_m3: Math.round(vol * 100) / 100,
        peso_kg: Math.round(kg),
        vehiculo: v.n,
        ayudantes: ayud,
        precio_min: red(base * (1 - TAR.rango_bajo)),
        precio_max: red(base * (1 + TAR.rango_alto)),
        moneda: TAR.moneda,
        no_reconocidos,
        detalle,
        nota: 'Tarifas de ejemplo. Volumen con 15 % de margen de embalaje.' + (no_reconocidos.length ? ' Hay objetos que no están en el catálogo: no se sumaron.' : ''),
      };
    }
    return { buscar, cotizar, norm };
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { crear };
  else raiz.CALCULO = crear(raiz.DATOS);
})(typeof window !== 'undefined' ? window : globalThis);
