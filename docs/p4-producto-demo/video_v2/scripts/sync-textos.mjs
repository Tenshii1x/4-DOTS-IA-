// Copia ../textos/rotulos.json (lo escribe el equipo de textos) a src/contenido/rotulos.json.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const raiz = join(dirname(fileURLToPath(import.meta.url)), "..");
const origen = join(raiz, "..", "textos", "rotulos.json");
const destino = join(raiz, "src", "contenido", "rotulos.json");

if (!existsSync(origen)) {
  console.log("No existe ../textos/rotulos.json todavía. Se mantienen los textos de ejemplo.");
  process.exit(0);
}

const texto = readFileSync(origen, "utf8").replace(/^\uFEFF/, "");
let datos;
try {
  datos = JSON.parse(texto);
} catch (e) {
  console.error("ERROR: ../textos/rotulos.json no es un JSON válido. No se copió nada.");
  console.error(String(e));
  process.exit(1);
}

const ids = ["problema", "solucion", "recorrido", "impacto", "cierre"];
const faltan = ids.filter((id) => !(datos.bloques ?? []).some((b) => b.id === id));
if (faltan.length > 0) {
  console.error(`ERROR: faltan bloques en rotulos.json: ${faltan.join(", ")}. No se copió nada.`);
  process.exit(1);
}

writeFileSync(destino, JSON.stringify(datos, null, 2) + "\n");
console.log("Textos copiados a src/contenido/rotulos.json");
