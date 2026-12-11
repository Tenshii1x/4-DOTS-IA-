#!/usr/bin/env node
// Prepara las fotos de los casos de demo para compartirlas con el equipo:
//  - las achica a 1600 px por el lado largo (suficiente para la visión, pesa ~300 KB),
//  - les QUITA los metadatos (incluida la ubicación GPS de tu casa),
//  - y les pone un nombre estándar: c1-sala-01-i1-f01.jpg
// Entrada:  fotos_originales/<caso>/<grupo>/i<intento>/<cualquier-nombre>.jpg   (NO se sube a git)
// Salida:   fotos/<caso>/<grupo>/<caso>-<grupo>-i<intento>-fNN.jpg              (sí se sube)
// Uso:      node preparar_fotos.mjs
// Requiere ffmpeg instalado (ya está en esta PC).

import { readdirSync, statSync, mkdirSync, existsSync } from "node:fs";
import { dirname, join, extname } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const AQUI = dirname(fileURLToPath(import.meta.url));
const ORIGEN = join(AQUI, "fotos_originales");
const DESTINO = join(AQUI, "fotos");
const EXT = new Set([".jpg", ".jpeg", ".png", ".webp", ".heic"]);

if (!existsSync(ORIGEN)) {
  console.error(`No existe ${ORIGEN}. Crea las carpetas así: fotos_originales/c1/sala-01/i1/ y pon ahí las fotos del celular.`);
  process.exit(1);
}
const ffmpeg = spawnSync("ffmpeg", ["-version"], { encoding: "utf8" });
if (ffmpeg.status !== 0) { console.error("No encuentro ffmpeg. Instálalo o avísale a Claude."); process.exit(1); }

const subdirs = (p) => readdirSync(p).filter((n) => statSync(join(p, n)).isDirectory()).sort();
let hechas = 0, fallas = 0;
for (const caso of subdirs(ORIGEN)) {
  for (const grupo of subdirs(join(ORIGEN, caso))) {
    for (const intentoDir of subdirs(join(ORIGEN, caso, grupo))) {
      const m = intentoDir.match(/^i?([12])$/i);
      if (!m) { console.warn(`  ! Salto ${caso}/${grupo}/${intentoDir}: la carpeta debe llamarse i1 o i2`); continue; }
      const intento = m[1];
      const fotos = readdirSync(join(ORIGEN, caso, grupo, intentoDir)).filter((n) => EXT.has(extname(n).toLowerCase())).sort();
      fotos.forEach((nombre, i) => {
        const salidaDir = join(DESTINO, caso, grupo);
        mkdirSync(salidaDir, { recursive: true });
        const final = `${caso}-${grupo}-i${intento}-f${String(i + 1).padStart(2, "0")}.jpg`;
        const r = spawnSync("ffmpeg", [
          "-y", "-loglevel", "error",
          "-i", join(ORIGEN, caso, grupo, intentoDir, nombre),
          "-vf", "scale='if(gt(iw,ih),min(1600,iw),-2)':'if(gt(iw,ih),-2,min(1600,ih))'",
          "-map_metadata", "-1", "-frames:v", "1", "-q:v", "3",
          join(salidaDir, final),
        ], { encoding: "utf8" });
        if (r.status === 0) { hechas++; console.log(`  ✓ ${caso}/${grupo}/${intentoDir}/${nombre}  →  fotos/${caso}/${grupo}/${final}`); }
        else { fallas++; console.error(`  ✗ ${nombre}: ${r.stderr.trim()}`); }
      });
    }
  }
}
console.log(`\n${hechas} foto(s) listas en fotos/ (sin GPS ni metadatos)${fallas ? `, ${fallas} con error` : ""}.`);
console.log("Revisa que ninguna haya quedado de costado; si pasa, gírala en el celular y vuelve a correr este script.");
