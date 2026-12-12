// Copia los datos reales a maqueta/datos/ y arma datos.js (así la maqueta abre con doble clic, sin servidor).
// Uso: node maqueta/sincronizar.mjs
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const AQUI = dirname(fileURLToPath(import.meta.url));
const DEMO = resolve(AQUI, "..", "..");               // docs/p4-producto-demo
const REPO = resolve(DEMO, "..", "..");
const CASOS = join(DEMO, "casos_demo");
const DATOS = join(AQUI, "datos");

// Seeds: primero el worktree de P2, luego el repo (cuando se integre la rama).
const seedsPosibles = [
  join(REPO, "..", "4-DOTS-IA-p4-seeds", "database", "seeds"),
  join(REPO, "database", "seeds"),
];
const SEEDS = seedsPosibles.find((p) => existsSync(join(p, "vehiculos.json")));
if (!SEEDS) { console.error("No encuentro vehiculos.json/tarifas.json. Busqué en:\n  " + seedsPosibles.join("\n  ")); process.exit(1); }

const leer = (p) => JSON.parse(readFileSync(p, "utf8"));
mkdirSync(DATOS, { recursive: true });

const esperados = {};
for (const f of readdirSync(join(CASOS, "esperados")).filter((n) => n.endsWith(".json")).sort()) {
  esperados[f.replace(/\.json$/, "")] = leer(join(CASOS, "esperados", f));
  cpSync(join(CASOS, "esperados", f), join(DATOS, "esperados_" + f));
}
cpSync(join(CASOS, "escenarios.json"), join(DATOS, "escenarios.json"));
cpSync(join(SEEDS, "vehiculos.json"), join(DATOS, "vehiculos.json"));
cpSync(join(SEEDS, "tarifas.json"), join(DATOS, "tarifas.json"));

// Fotos: fotos/<caso>/<grupo>/<caso>-<grupo>-i<n>-fNN.jpg  →  datos/fotos/...
const fotos = {};   // "c1-sala-01-i1": ["datos/fotos/c1/sala-01/c1-sala-01-i1-f01.jpg", ...]
const FOTOS = join(CASOS, "fotos");
rmSync(join(DATOS, "fotos"), { recursive: true, force: true });
if (existsSync(FOTOS)) {
  for (const caso of readdirSync(FOTOS)) {
    const dc = join(FOTOS, caso); if (!statSync(dc).isDirectory()) continue;
    for (const grupo of readdirSync(dc)) {
      const dg = join(dc, grupo); if (!statSync(dg).isDirectory()) continue;
      for (const n of readdirSync(dg).sort()) {
        const m = n.match(/-i(\d+)-f\d+\.(jpe?g|png|webp)$/i); if (!m) continue;
        mkdirSync(join(DATOS, "fotos", caso, grupo), { recursive: true });
        cpSync(join(dg, n), join(DATOS, "fotos", caso, grupo, n));
        (fotos[`${caso}-${grupo}-i${m[1]}`] ||= []).push(`datos/fotos/${caso}/${grupo}/${n}`);
      }
    }
  }
}

const todo = {
  generado: new Date().toISOString(),
  seeds_origen: SEEDS,
  escenarios: leer(join(CASOS, "escenarios.json")),
  esperados, vehiculos: leer(join(SEEDS, "vehiculos.json")), tarifas: leer(join(SEEDS, "tarifas.json")), fotos,
};
writeFileSync(join(DATOS, "datos.js"), "window.DATOS = " + JSON.stringify(todo) + ";\n");
console.log(`OK · ${Object.keys(esperados).length} esperados · ${Object.keys(fotos).length} tomas con foto real (las demás usan recuadro gris) · seeds: ${SEEDS}`);
