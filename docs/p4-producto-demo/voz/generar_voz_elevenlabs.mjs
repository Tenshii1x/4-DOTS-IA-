// Genera la voz del video con ElevenLabs y la deja calzada con los bloques del video.
//
// Uso (desde esta carpeta):
//   node generar_voz_elevenlabs.mjs --listar                 → muestra las voces de tu cuenta (id y nombre)
//   node generar_voz_elevenlabs.mjs --voz <ID> [--modelo eleven_multilingual_v2]
//   node generar_voz_elevenlabs.mjs --desde-carpeta <carpeta>   → usa 7 audios ya descargados de la web
//        (mp3 o wav, se toman en orden alfabético: el 1.º es el párrafo 1, etc.). No necesita clave.
//
// La clave se lee de la variable ELEVENLABS_API_KEY o del archivo
// C:\Users\Usuario\Desktop\_CLAVES_ANDY\elevenlabs.txt (solo la clave, una línea). Nunca se sube a git.
//
// Qué hace: lee ../textos/voz.txt (7 párrafos), pide un audio por párrafo, lo coloca en el segundo
// de su bloque y, si un párrafo dura más que su espacio, lo acelera un poco (máx. 1.15x) para que entre.
// Resultado: voz/out/voz_elevenlabs.mp3 (120 s) y copia en ../video_v2/public/voz.mp3 y ../video/public/voz.mp3
// (la voz anterior se guarda como voz_anterior.mp3 en cada carpeta; no se borra).
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const aqui = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const arg = (n, d) => { const i = args.indexOf(n); return i >= 0 ? args[i + 1] : d; };

const carpetaLocal = arg("--desde-carpeta");
const archivoClave = "C:/Users/Usuario/Desktop/_CLAVES_ANDY/elevenlabs.txt";
const clave = (process.env.ELEVENLABS_API_KEY || (existsSync(archivoClave) ? readFileSync(archivoClave, "utf8") : "")).trim();
if (!clave && !carpetaLocal) {
  console.error("Falta la clave de ElevenLabs. Guárdala en " + archivoClave + " (una línea) y vuelve a correr.");
  process.exit(1);
}
const API = "https://api.elevenlabs.io/v1";
const cab = { "xi-api-key": clave };

if (args.includes("--listar")) {
  const r = await fetch(`${API}/voices`, { headers: cab });
  if (!r.ok) { console.error("Error", r.status, await r.text()); process.exit(1); }
  const { voices } = await r.json();
  for (const v of voices) console.log(`${v.voice_id}  ${v.name}  ${JSON.stringify(v.labels ?? {})}`);
  process.exit(0);
}

const voz = arg("--voz");
if (!voz && !carpetaLocal) { console.error("Indica la voz: --voz <ID> (usa --listar para verlas)"); process.exit(1); }
const modelo = arg("--modelo", "eleven_multilingual_v2");

// Inicio y fin (s) de cada párrafo dentro del video de 2:00.
// 11/12 noche: ajustados a la voz latina descargada de la web (párrafos 2 y 5 más largos).
const HUECOS = [
  [0.6, 21.6],   // problema
  [22.2, 43.0],  // solución
  [43.2, 57.8],  // caso 1
  [58.0, 70.0],  // caso 2
  [70.2, 97.2],  // caso 3
  [97.4, 109.2], // impacto
  [109.6, 119.6] // cierre
];

const parrafos = readFileSync(join(aqui, "..", "textos", "voz.txt"), "utf8")
  .replace(/^\uFEFF/, "").replace(/\r/g, "").trim().split(/\n\s*\n/);
if (parrafos.length !== HUECOS.length) {
  console.error(`voz.txt tiene ${parrafos.length} párrafos; se esperaban ${HUECOS.length}.`);
  process.exit(1);
}

const out = join(aqui, "out");
mkdirSync(out, { recursive: true });
const dur = (f) => parseFloat(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).toString());

let locales = [];
if (carpetaLocal) {
  locales = readdirSync(carpetaLocal).filter((f) => /\.(mp3|wav|m4a)$/i.test(f)).sort().map((f) => join(carpetaLocal, f));
  if (locales.length !== parrafos.length) { console.error(`En ${carpetaLocal} hay ${locales.length} audios; se esperaban ${parrafos.length} (uno por párrafo).`); process.exit(1); }
  locales.forEach((f, i) => console.log(`Párrafo ${i + 1} ← ${f}`));
}

const piezas = [];
for (let i = 0; i < parrafos.length; i++) {
  const crudo = join(out, `p${i + 1}.mp3`);
  if (carpetaLocal) {
    // quita el silencio del inicio y del final que deja la web
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", locales[i], "-af", "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse", "-ar", "44100", crudo]);
  } else {
  const r = await fetch(`${API}/text-to-speech/${voz}?output_format=mp3_44100_128`, {
    method: "POST",
    headers: { ...cab, "Content-Type": "application/json", Accept: "audio/mpeg" },
    body: JSON.stringify({
      text: parrafos[i],
      model_id: modelo,
      voice_settings: { stability: 0.45, similarity_boost: 0.8, style: 0.25, use_speaker_boost: true },
    }),
  });
  if (!r.ok) { console.error(`Párrafo ${i + 1}: error ${r.status}`, await r.text()); process.exit(1); }
  writeFileSync(crudo, Buffer.from(await r.arrayBuffer()));
  }
  const [ini, fin] = HUECOS[i];
  const d = dur(crudo);
  const espacio = fin - ini;
  let final = crudo;
  if (d > espacio) {
    const factor = Math.min(1.15, d / espacio);
    final = join(out, `p${i + 1}_ajustado.mp3`);
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", crudo, "-filter:a", `atempo=${factor.toFixed(3)}`, final]);
    const d2 = dur(final);
    console.log(`Párrafo ${i + 1}: ${d.toFixed(1)} s → ${d2.toFixed(1)} s (acelerado x${factor.toFixed(2)})${d2 > espacio ? "  ⚠ aún no entra: acorta el texto" : ""}`);
  } else {
    console.log(`Párrafo ${i + 1}: ${d.toFixed(1)} s (espacio ${espacio.toFixed(1)} s)`);
  }
  piezas.push({ archivo: final, ini });
}

const entradas = piezas.flatMap((p) => ["-i", p.archivo]);
const filtros = piezas.map((p, i) => `[${i}]adelay=${Math.round(p.ini * 1000)}|${Math.round(p.ini * 1000)}[a${i}]`).join(";");
const mezcla = piezas.map((_, i) => `[a${i}]`).join("");
const destino = join(out, "voz_elevenlabs.mp3");
execFileSync("ffmpeg", ["-loglevel", "error", "-y", ...entradas, "-filter_complex",
  `${filtros};${mezcla}amix=inputs=${piezas.length}:normalize=0,apad=whole_dur=120,atrim=0:120,loudnorm=I=-16:TP=-1.5:LRA=11`,
  "-c:a", "libmp3lame", "-b:a", "192k", destino]);
console.log("Listo:", destino);

for (const carpeta of args.includes("--sin-copiar") ? [] : ["video_v2", "video"]) {
  const pub = join(aqui, "..", carpeta, "public");
  if (!existsSync(pub)) continue;
  const actual = join(pub, "voz.mp3");
  const respaldo = join(pub, "voz_anterior.mp3");
  if (existsSync(actual) && !existsSync(respaldo)) copyFileSync(actual, respaldo);
  copyFileSync(destino, actual);
  console.log("Copiada a", actual);
}
