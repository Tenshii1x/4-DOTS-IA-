#!/usr/bin/env node
// Genera las respuestas esperadas del agente (CT-002 Â· ResultadoAnalisis) para los 3 casos de demo.
// Une escenarios.json (calidad, estado, acciones de cada toma) con inventario_referencia.csv (objetos).
// Uso:  node generar_esperados.mjs          â†’ escribe esperados/*.json y valida
//       node generar_esperados.mjs --check  â†’ solo valida, no escribe
// Sin dependencias. Acepta el CSV guardado por Excel con coma o punto y coma y con decimales con coma.

import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const AQUI = dirname(fileURLToPath(import.meta.url));
const SOLO_VALIDAR = process.argv.includes("--check");
const ESTADOS = ["awaiting_images", "analyzing", "awaiting_information", "awaiting_confirmation", "manual_review", "calculating", "completed", "failed"];
const TIPOS_ACCION = ["otra_fotografia", "confirmar_contenido", "confirmar_peso", "confirmar_medidas"];
const METODOS = ["descripcion", "fotografia", "peso_manual", "desconocido"];
const TIPOS_DATO = ["medido", "estimado", "simulado", "desconocido"];

function leerCsv(ruta) {
  let texto = readFileSync(ruta, "utf8").replace(/^ï»¿/, "");
  const primera = texto.split(/\r?\n/, 1)[0];
  const sep = (primera.match(/;/g) || []).length > (primera.match(/,/g) || []).length ? ";" : ",";
  const filas = [];
  let fila = [], campo = "", comillas = false;
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i];
    if (comillas) {
      if (c === '"' && texto[i + 1] === '"') { campo += '"'; i++; }
      else if (c === '"') comillas = false;
      else campo += c;
    } else if (c === '"') comillas = true;
    else if (c === sep) { fila.push(campo); campo = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && texto[i + 1] === "\n") i++;
      fila.push(campo); campo = "";
      if (fila.some((x) => x.trim() !== "")) filas.push(fila);
      fila = [];
    } else campo += c;
  }
  if (campo !== "" || fila.length) { fila.push(campo); if (fila.some((x) => x.trim() !== "")) filas.push(fila); }
  const cab = filas.shift().map((h) => h.trim());
  return { sep, filas: filas.map((f) => Object.fromEntries(cab.map((h, i) => [h, (f[i] ?? "").trim()]))) };
}

const num = (v) => {
  if (v === undefined || v === null || String(v).trim() === "") return null;
  const n = Number(String(v).replace(",", "."));
  return Number.isFinite(n) ? n : NaN;
};

const errores = [];
const err = (donde, msg) => errores.push(`${donde}: ${msg}`);

const { filas } = leerCsv(join(AQUI, "inventario_referencia.csv"));
const escenarios = JSON.parse(readFileSync(join(AQUI, "escenarios.json"), "utf8"));

const salida = [];
for (const esc of escenarios.escenarios) {
  const donde = `${esc.caso}/${esc.grupo_id}/intento ${esc.intento}`;
  if (!ESTADOS.includes(esc.estado)) err(donde, `estado invÃ¡lido "${esc.estado}"`);
  if (!["ok", "repetir"].includes(esc.calidad)) err(donde, `calidad invÃ¡lida "${esc.calidad}"`);
  if (esc.calidad === "repetir" && !esc.motivo) err(donde, "motivo obligatorio cuando calidad es repetir");
  if (![1, 2].includes(esc.intento)) err(donde, "intento debe ser 1 o 2 (nunca una tercera toma)");

  const lineas = filas.filter((f) => f.caso === esc.caso && f.grupo_id === esc.grupo_id && Number(f.intento) === esc.intento);
  if (!lineas.length) err(donde, "no hay objetos en el CSV para esta toma");
  if (esc.calidad === "ok" && !lineas.length) err(donde, "con calidad ok debe haber objetos");

  const objetos = lineas.map((f) => {
    const d = `${donde} Â· ${f.objeto_ref}`;
    const medidas = [num(f.largo_cm), num(f.ancho_cm), num(f.alto_cm)];
    const tieneMedidas = medidas.every((m) => m !== null);
    if (medidas.some((m) => Number.isNaN(m) || (m !== null && m <= 0))) err(d, "medidas deben ser nÃºmeros > 0");
    if (!tieneMedidas && medidas.some((m) => m !== null)) err(d, "medidas incompletas: van las 3 o ninguna");
    const [pmin, pest, pmax] = [num(f.peso_min_kg), num(f.peso_estimado_kg), num(f.peso_max_kg)];
    if ([pmin, pest, pmax].some((p) => Number.isNaN(p) || (p !== null && p <= 0))) err(d, "pesos deben ser > 0 (un peso desconocido va vacÃ­o, nunca 0)");
    if (pest === null && (pmin !== null || pmax !== null)) err(d, "si hay min o max, el peso estimado es obligatorio");
    if (pest !== null && pmin !== null && pmin > pest) err(d, "peso_min mayor que el estimado");
    if (pest !== null && pmax !== null && pmax < pest) err(d, "peso_max menor que el estimado");
    for (const k of ["tipo_dato_medidas", "tipo_dato_peso"]) if (f[k] && !TIPOS_DATO.includes(f[k])) err(d, `${k} debe ser medido, estimado, simulado o desconocido`);
    const cantidad = Number(f.cantidad);
    if (!Number.isInteger(cantidad) || cantidad < 1) err(d, "cantidad debe ser un entero â‰¥ 1");
    const conCatalogo = Boolean(f.catalogo_id);
    return {
      id: `obj-${f.objeto_ref.toLowerCase()}`,
      grupo_id: esc.grupo_id,
      catalogo_id: f.catalogo_id || null,
      nombre: f.nombre,
      categoria: f.categoria || null,
      cantidad,
      medidas_cm: tieneMedidas ? medidas : null,
      origen_medidas: tieneMedidas ? (conCatalogo ? "catalogo" : "estimacion_ia") : "desconocido",
      contenido: f.contenido || null,
      peso_unitario_kg: pest !== null ? { min: pmin, estimado: pest, max: pmax } : null,
      origen_peso: pest !== null ? (conCatalogo ? "catalogo" : "estimacion_ia") : "desconocido",
      requiere_revision: /^s[iÃ­]$/i.test(f.requiere_revision),
    };
  });

  const acciones = (esc.acciones || []).map((a, i) => {
    const d = `${donde} Â· acciÃ³n ${i + 1}`;
    if (!TIPOS_ACCION.includes(a.tipo)) err(d, `tipo invÃ¡lido "${a.tipo}"`);
    for (const m of a.metodos_permitidos || []) if (!METODOS.includes(m)) err(d, `mÃ©todo invÃ¡lido "${m}"`);
    if (esc.intento === 2 && (a.tipo === "otra_fotografia" || (a.metodos_permitidos || []).includes("fotografia")))
      err(d, "en la 2.Âª toma no se puede pedir otra foto");
    const objeto = a.objeto_ref ? objetos.find((o) => o.id === `obj-${a.objeto_ref.toLowerCase()}`) : null;
    if (a.objeto_ref && !objeto) err(d, `objeto_ref ${a.objeto_ref} no estÃ¡ en esta toma`);
    return {
      id: `act-${esc.caso}-${esc.grupo_id}-${esc.intento}-${i + 1}`,
      objeto_id: objeto ? objeto.id : null,
      grupo_id: esc.grupo_id,
      tipo: a.tipo,
      pregunta: a.pregunta,
      metodos_permitidos: a.metodos_permitidos,
      bloquea_cotizacion: a.bloquea_cotizacion !== false,
    };
  });

  const resultado = {
    cotizacion_id: `${escenarios.cotizacion_prefijo}-${esc.caso.toUpperCase()}`,
    grupo_id: esc.grupo_id,
    intento: esc.intento,
    estado: esc.estado,
    calidad: esc.calidad,
    motivo: esc.motivo || "",
    objetos,
    acciones_requeridas: acciones,
  };
  const total = objetos.reduce((s, o) => s + o.cantidad, 0);
  salida.push({ archivo: `${esc.caso}_${esc.grupo_id}_i${esc.intento}.json`, resultado, total, descripcion: esc.descripcion });
}

// En este caso las cajas son las seis visibles en la foto; i2 recoge su contenido
// agrupado (2 ropa + 1 libros + 1 cocina) y conserva sofÃ¡ y lÃ¡mpara: total 6.
const cajasFinal = salida.find((s) => s.resultado.grupo_id === "sala-cajas-01" && s.resultado.intento === 2);
if (cajasFinal && cajasFinal.total !== 8) err("c3/sala-cajas-01/intento 2", `debe sumar 8 objetos y suma ${cajasFinal.total}`);

if (errores.length) {
  console.error(`âœ— ${errores.length} problema(s):\n- ` + errores.join("\n- "));
  process.exit(1);
}

if (!SOLO_VALIDAR) {
  const dir = join(AQUI, "esperados");
  mkdirSync(dir, { recursive: true });
  for (const s of salida) {
    const nota = {
      _nota: "Respuesta esperada del agente (CT-002). Comparar: catalogo_id y cantidad exactos; medidas Â±15 %; peso dentro de [min, max]; calidad, estado y tipo de acciÃ³n exactos. Las medidas y pesos son la referencia de P4 (ver tipo_dato en inventario_referencia.csv).",
      _escenario: s.descripcion,
    };
    writeFileSync(join(dir, s.archivo), JSON.stringify({ ...nota, ...s.resultado }, null, 2) + "\n", "utf8");
  }
}
for (const s of salida) console.log(`âœ“ ${s.archivo.padEnd(34)} ${s.resultado.calidad.padEnd(8)} ${s.resultado.estado.padEnd(22)} ${String(s.total).padStart(2)} objetos Â· ${s.resultado.acciones_requeridas.map((a) => a.tipo).join(", ") || "sin acciones"}`);
console.log(SOLO_VALIDAR ? "ValidaciÃ³n OK (no se escribiÃ³ nada)." : `Listo: ${salida.length} archivos en esperados/.`);

