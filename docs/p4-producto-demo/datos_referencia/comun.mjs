// Utilidades compartidas por exportar_csv.mjs y validar_seeds.mjs (Node puro, sin dependencias).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const AQUI = path.dirname(fileURLToPath(import.meta.url));
export const SEEDS = path.resolve(AQUI, '..', '..', '..', 'database', 'seeds');
export const FUENTES_MD = path.join(AQUI, 'FUENTES.md');

export function leerJson(nombre) {
  return JSON.parse(fs.readFileSync(path.join(SEEDS, nombre), 'utf8'));
}

export function archivosCatalogo() {
  return fs.readdirSync(SEEDS).filter((f) => /^catalogo_.+\.json$/.test(f)).sort();
}

/** Lee la tabla de FUENTES.md: | `id` | tipo | descripción | URL | */
export function leerFuentes() {
  const fuentes = new Map();
  for (const linea of fs.readFileSync(FUENTES_MD, 'utf8').split(/\r?\n/)) {
    const m = linea.match(/^\|\s*`([^`]+)`\s*\|\s*(medido|estimado|simulado)\s*\|(.*)\|(.*)\|\s*$/);
    if (m) fuentes.set(m[1], { tipo: m[2], descripcion: m[3].trim(), url: m[4].trim() });
  }
  return fuentes;
}
