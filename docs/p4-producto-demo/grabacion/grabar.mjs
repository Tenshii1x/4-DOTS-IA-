// Graba el recorrido de la app (o de la maqueta) como MP4 vertical de celular.
//
//   node grabar.mjs --url http://localhost:5173                  (app real, usa guion_recorrido.json)
//   node grabar.mjs --maqueta                                    (maqueta de respaldo, usa guion_maqueta.json)
//   opciones: --guion archivo.json  --salida nombre  --copiar  --headed  --lento 120  --recortar 0
//
// Necesita: npm i -D playwright  +  npx playwright install chromium   (ya está hecho en esta carpeta)
import { chromium } from "playwright";
import { spawnSync } from "node:child_process";
import { createServer } from "node:http";
import { writeFileSync, copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, createReadStream } from "node:fs";
import { dirname, extname, join, resolve, isAbsolute } from "node:path";
import { fileURLToPath } from "node:url";

const AQUI = dirname(fileURLToPath(import.meta.url));
const DEMO = resolve(AQUI, "..");
const REPO = resolve(DEMO, "..", "..");

/* ---------- argumentos ---------- */
const args = process.argv.slice(2);
const flag = (n) => args.includes("--" + n);
const val = (n, d) => { const i = args.indexOf("--" + n); return i >= 0 && args[i + 1] && !args[i + 1].startsWith("--") ? args[i + 1] : d; };
const MAQUETA = flag("maqueta");
const GUION = resolve(AQUI, val("guion", MAQUETA ? "guion_maqueta.json" : "guion_recorrido.json"));
const SALIDA = val("salida", MAQUETA ? "recorrido_maqueta" : "recorrido");
const COPIAR = flag("copiar");
const HEADED = flag("headed");
if (flag("ayuda") || flag("help")) { console.log("Uso: node grabar.mjs --url http://localhost:5173 [--guion f.json] [--salida nombre] [--copiar] [--headed] [--lento ms]\n     node grabar.mjs --maqueta"); process.exit(0); }
if (!existsSync(GUION)) { console.error("No existe el guion: " + GUION); process.exit(1); }
const G = JSON.parse(readFileSync(GUION, "utf8"));

const ANCHO = G.viewport?.ancho ?? 390, ALTO = G.viewport?.alto ?? 844, ESCALA = G.viewport?.escala ?? 2;
const LENTO = Number(val("lento", G.slowMo ?? 60));

/* ---------- servidor estático para la maqueta ---------- */
const MIME = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".css": "text/css" };
let servidor = null, BASE = val("url", G.url_base ?? "http://localhost:5173");
if (MAQUETA) {
  const raiz = join(AQUI, "maqueta");
  servidor = createServer((req, res) => {
    const p = decodeURIComponent(new URL(req.url, "http://x").pathname);
    const f = join(raiz, p === "/" ? "index.html" : p);
    if (!f.startsWith(raiz) || !existsSync(f) || !statSync(f).isFile()) { res.writeHead(404); return res.end("no existe"); }
    res.writeHead(200, { "content-type": MIME[extname(f)] ?? "application/octet-stream" }); createReadStream(f).pipe(res);
  });
  await new Promise((r) => servidor.listen(0, "127.0.0.1", r));
  BASE = `http://127.0.0.1:${servidor.address().port}`;
}
const urlDe = (u) => (/^https?:|^file:/.test(u) ? u : BASE.replace(/\/$/, "") + (u.startsWith("/") ? u : "/" + u));
const archivo = (r) => {                                  // rutas de fotos: absolutas, o relativas al repo / a esta carpeta
  if (isAbsolute(r)) return r;
  for (const base of [REPO, AQUI, DEMO]) { const p = resolve(base, r); if (existsSync(p)) return p; }
  throw new Error("No encuentro el archivo: " + r);
};

/* ---------- cursor visible (círculo que sigue y marca los toques) ---------- */
const CURSOR_JS = () => {
  const poner = () => {
    if (document.getElementById("__cur")) return;
    const st = document.createElement("style");
    st.textContent = `#__cur{position:fixed;z-index:2147483647;left:0;top:0;width:30px;height:30px;margin:-15px 0 0 -15px;border-radius:50%;
      background:rgba(37,99,235,.28);border:2.5px solid rgba(37,99,235,.9);pointer-events:none;transition:transform .08s,background .1s;box-shadow:0 2px 8px rgba(0,0,0,.25)}
      #__cur.d{transform:scale(.7);background:rgba(37,99,235,.55)}
      .__rip{position:fixed;z-index:2147483646;width:30px;height:30px;margin:-15px 0 0 -15px;border-radius:50%;border:3px solid rgba(37,99,235,.8);pointer-events:none;animation:__r .55s ease-out forwards}
      @keyframes __r{from{transform:scale(.6);opacity:1}to{transform:scale(2.6);opacity:0}}`;
    document.documentElement.appendChild(st);
    const c = document.createElement("div"); c.id = "__cur"; c.style.display = "none"; document.documentElement.appendChild(c);
    const mover = (e) => { c.style.display = "block"; c.style.left = e.clientX + "px"; c.style.top = e.clientY + "px"; };
    addEventListener("mousemove", mover, true);
    addEventListener("mousedown", (e) => { mover(e); c.classList.add("d"); const r = document.createElement("div"); r.className = "__rip"; r.style.left = e.clientX + "px"; r.style.top = e.clientY + "px"; document.documentElement.appendChild(r); setTimeout(() => r.remove(), 600); }, true);
    addEventListener("mouseup", () => c.classList.remove("d"), true);
  };
  if (document.documentElement) poner(); else document.addEventListener("DOMContentLoaded", poner);
  document.addEventListener("DOMContentLoaded", poner);
};

/* ---------- grabación ---------- */
const TMP = join(AQUI, ".pw-tmp"); rmSync(TMP, { recursive: true, force: true }); mkdirSync(TMP, { recursive: true });
const OUT = join(AQUI, "out"); mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ headless: !HEADED, slowMo: LENTO });
const ctx = await browser.newContext({
  viewport: { width: ANCHO, height: ALTO }, deviceScaleFactor: ESCALA, isMobile: true, hasTouch: false, locale: "es-PE",
});
if (G.cursor !== false) await ctx.addInitScript(CURSOR_JS);
const page = await ctx.newPage();
const T0 = Date.now(); const seg = () => (Date.now() - T0) / 1000;
// Video propio: fotos rápidas de la pantalla por CDP. (El grabador de Playwright y el screencast de Chrome
// ignoran el zoom 2x y dejan la imagen borrosa; captureScreenshot sí lo respeta.)
const cdp = await ctx.newCDPSession(page);
const cuadros = []; let llegada0 = null, grabando = false, lazo = Promise.resolve();
const iniciarCaptura = () => { if (grabando || cuadros.length) return; grabando = true; lazo = (async () => {
  while (grabando) {
    try {
      const r = await Promise.race([cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 82, optimizeForSpeed: true, clip: { x: 0, y: 0, width: ANCHO, height: ALTO, scale: ESCALA } }), new Promise((_, no) => setTimeout(() => no(new Error("lento")), 4000))]);
      const ahora = Date.now() / 1000;
      if (llegada0 === null) llegada0 = ahora - T0 / 1000;
      cuadros.push({ t: ahora, data: Buffer.from(r.data, "base64") });
    } catch { await new Promise((r) => setTimeout(r, 30)); }
  }
})(); };
page.on("pageerror", (e) => console.warn("  [error de la página]", e.message));
page.on("console", (m) => { if (m.type() === "error") console.warn("  [consola]", m.text()); });

let marcaIni = null, marcaFin = null, cursorX = ANCHO / 2, cursorY = ALTO * 0.8;
const pausa = (ms) => page.waitForTimeout(ms);

async function moverA(x, y, pasos = 18) { await page.mouse.move(cursorX, cursorY); await page.mouse.move(x, y, { steps: pasos }); cursorX = x; cursorY = y; }
async function tocar(selector, paso) {
  const loc = page.locator(selector).first();
  await loc.waitFor({ state: "visible", timeout: paso.timeout ?? 15000 });
  await loc.scrollIntoViewIfNeeded();
  const b = await loc.boundingBox();
  if (G.cursor !== false) { await moverA(b.x + b.width / 2, b.y + b.height / 2); await pausa(paso.antes_ms ?? 250); await page.mouse.down(); await pausa(90); await page.mouse.up(); }
  else await loc.click();
}

async function hacer(p, n) {
  const a = p.accion;
  console.log(`  ${String(n + 1).padStart(2)}. ${a}${p.selector ? " " + p.selector : ""}${p.ms ? " " + p.ms + "ms" : ""}${p.url ? " " + p.url : ""}`);
  switch (a) {
    case "goto": await page.goto(urlDe(p.url ?? "/"), { waitUntil: p.espera ?? "load" }); break;
    case "click": await tocar(p.selector, p); break;
    case "fill": {
      const loc = page.locator(p.selector).first(); await loc.waitFor({ state: "visible", timeout: p.timeout ?? 15000 });
      if (G.cursor !== false) await tocar(p.selector, p); else await loc.click();
      await loc.fill(""); await loc.pressSequentially(p.texto, { delay: p.delay_ms ?? 70 }); break;
    }
    case "setInputFiles": case "subir": {
      const loc = page.locator(p.selector).first(); await loc.waitFor({ state: "attached", timeout: p.timeout ?? 15000 });
      await loc.setInputFiles((Array.isArray(p.archivos) ? p.archivos : [p.archivos]).map(archivo)); break;
    }
    case "press": await page.keyboard.press(p.tecla); break;
    case "wait": case "pausa": await pausa(p.ms ?? 1000); break;
    case "scroll": {
      const fn = (d) => { const el = d.sel ? document.querySelector(d.sel) : document.scrollingElement; el?.scrollBy({ top: d.y, behavior: "smooth" }); };
      await page.evaluate(fn, { sel: p.selector ?? null, y: p.y ?? 400 }); await pausa(p.ms ?? 700); break;
    }
    case "esperar": await page.locator(p.selector).first().waitFor({ state: "visible", timeout: p.timeout ?? 30000 }); break;
    case "esperar_js": await page.waitForFunction(p.expresion, null, { timeout: p.timeout ?? 90000, polling: 200 }); break;
    case "marca_inicio": iniciarCaptura(); marcaIni = seg(); break;
    case "marca_fin": marcaFin = seg(); grabando = false; break;
    default: throw new Error("Acción desconocida en el guion: " + a);
  }
}

console.log(`Grabando ${MAQUETA ? "la MAQUETA" : "la APP"} en ${BASE}  (${ANCHO}x${ALTO} @${ESCALA}x, slowMo ${LENTO} ms)`);
let fallo = null;
if (!G.pasos.some((p) => p.accion === "marca_inicio")) iniciarCaptura();   // sin marcas: graba todo
try { for (let n = 0; n < G.pasos.length; n++) await hacer(G.pasos[n], n); }
catch (e) { fallo = e; console.error("\n✗ Falló un paso del guion:\n  " + e.message.split("\n")[0]); }


await pausa(300);
grabando = false;
await Promise.race([lazo, pausa(5000)]);
await ctx.close(); await browser.close(); servidor?.close();
if (cuadros.length < 2) { console.error("No se capturaron cuadros de video."); process.exit(1); }
const dirCuadros = join(TMP, "cuadros"); mkdirSync(dirCuadros, { recursive: true });
let lista = "";
cuadros.forEach((c, i) => {
  const nombre = `c${String(i).padStart(5, "0")}.jpg`; writeFileSync(join(dirCuadros, nombre), c.data);
  const dur = i < cuadros.length - 1 ? Math.max(0.001, cuadros[i + 1].t - c.t) : 0.5;
  lista += `file '${nombre}'\nduration ${dur.toFixed(4)}\n`;
});
lista += `file '${`c${String(cuadros.length - 1).padStart(5, "0")}.jpg`}'\n`;
writeFileSync(join(dirCuadros, "lista.txt"), lista);
const inicioVideo = llegada0 ?? 0;                       // segundo (desde T0) en que empieza el primer cuadro
const webm = join(dirCuadros, "lista.txt");
console.log(`  ${cuadros.length} cuadros capturados en ${(cuadros.at(-1).t - cuadros[0].t).toFixed(1)} s · marcas ${marcaIni?.toFixed(1)} → ${marcaFin?.toFixed(1)} s`);

/* ---------- a MP4 ---------- */
const mp4 = join(OUT, SALIDA + ".mp4");
const ff = ["-y"];
const ini = flag("recortar") ? Number(val("recortar", 0)) : 0;
ff.push("-f", "concat", "-safe", "0", "-i", webm);
if (ini > 0) ff.push("-ss", ini.toFixed(2));
ff.push("-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", "-an", mp4);
const r = spawnSync("ffmpeg", ff, { encoding: "utf8" });
if (r.status !== 0) { console.error("ffmpeg falló:\n" + r.stderr.slice(-800)); process.exit(1); }
if (!flag("conservar")) rmSync(TMP, { recursive: true, force: true });

const pr = spawnSync("ffprobe", ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name:format=duration", "-of", "default=nw=1", mp4], { encoding: "utf8" });
console.log(`\n✓ ${mp4}\n${pr.stdout.trim().split("\n").map((l) => "   " + l).join("\n")}`);
if (COPIAR) {
  const dest = join(DEMO, "video", "public", "recorrido.mp4"); mkdirSync(dirname(dest), { recursive: true });
  copyFileSync(mp4, dest); console.log(`✓ copiado a ${dest}`);
}
if (fallo) { console.error("\nOJO: el guion se cortó por el error de arriba; el MP4 puede quedar incompleto."); process.exit(2); }
