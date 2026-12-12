// Revisa la carpeta public/ y anota qué archivos existen en src/contenido/archivos.json.
// El video usa esta lista (además de la que entrega Remotion) para decidir si muestra
// el clip real o la escena 3D de reemplazo.
import { readdirSync, statSync, writeFileSync, mkdirSync } from "node:fs";
import { join, relative, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const raiz = join(dirname(fileURLToPath(import.meta.url)), "..");
const publicDir = join(raiz, "public");
const salida = join(raiz, "src", "contenido", "archivos.json");

const listar = (dir) =>
  readdirSync(dir).flatMap((nombre) => {
    const ruta = join(dir, nombre);
    return statSync(ruta).isDirectory() ? listar(ruta) : [ruta];
  });

const archivos = listar(publicDir)
  .map((r) => relative(publicDir, r).split("\\").join("/"))
  .filter((r) => !r.endsWith(".gitkeep"))
  .sort();

mkdirSync(dirname(salida), { recursive: true });
writeFileSync(salida, JSON.stringify({ archivos }, null, 2) + "\n");

const esperados = [
  "recorrido.mp4",
  "clips/problema.mp4",
  "clips/solucion.mp4",
  "voz.mp3",
  "musica.mp3",
];
console.log("Archivos del video (public/):");
for (const e of esperados) {
  console.log(`  ${archivos.includes(e) ? "[OK]   " : "[falta]"} ${e}`);
}
console.log("Lista guardada en src/contenido/archivos.json");
