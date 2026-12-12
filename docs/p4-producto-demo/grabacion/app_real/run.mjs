import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { mkdir, rename, rm, writeFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mockRoute } from './mock.mjs';

const dir = dirname(fileURLToPath(import.meta.url));
const repo = resolve(dir, '../../../..');
const front = 'C:/Users/Usuario/Projects/4-DOTS-IA-frontend-demo/frontend';
const liveApi = process.argv.find(arg => arg.startsWith('--api='))?.slice('--api='.length);
if (liveApi && !/^https?:\/\//.test(liveApi)) throw new Error('Usa --api=https://... con la URL base de la API.');
const out = join(dir, 'out'), control = join(out, 'control'), tmp = join(dir, '.tmp');
await rm(out, { recursive: true, force: true }); await rm(tmp, { recursive: true, force: true });
await mkdir(control, { recursive: true }); await mkdir(tmp, { recursive: true });
  const vite = spawn('npm.cmd', ['run', 'dev', '--', '--host', '127.0.0.1'], { cwd: front, env: { ...process.env, VITE_API_BASE_URL: liveApi || 'http://mock.local/api' }, stdio: 'ignore', windowsHide: true, shell: true });
let browser;
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function runFfmpeg(args) {
  const ff = spawn('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args], { stdio: 'inherit', windowsHide: true });
  await new Promise((res, rej) => { ff.on('exit', x => x === 0 ? res() : rej(Error(`ffmpeg ${x}`))); });
}
try {
  for (let i = 0; i < 60; i++) { try { if ((await fetch('http://127.0.0.1:5173')).ok) break; } catch {} await sleep(500); }
  browser = await chromium.launch({ headless: true });
  const cases = [
    { id: 'c1', files: ['c1/sala-01/c1-sala-01-i1-f01.jpg', 'c1/cocina-01/c1-cocina-01-i1-f01.jpg'] },
    { id: 'c2', files: ['c2/dormitorio-01/c2-dormitorio-01-i1-f01.jpg', 'c2/dormitorio-01/c2-dormitorio-01-i2-f01.jpg'] },
    { id: 'c3', files: ['c3/sala-cajas-01/c3-sala-cajas-01-i1-f01.jpg'] },
  ];
  for (const c of cases) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'es-PE', recordVideo: { dir: tmp, size: { width: 780, height: 1688 } } });
    await ctx.addInitScript(() => {
      const s = document.createElement('style'); s.textContent = '#__demo_cursor{position:fixed;z-index:2147483647;left:0;top:0;width:22px;height:22px;margin:-11px;border-radius:50%;background:rgba(37,99,235,.25);border:2px solid #2563eb;box-shadow:0 2px 7px #0005;pointer-events:none;display:none}.__demo_ripple{position:fixed;z-index:2147483646;width:26px;height:26px;margin:-13px;border:2px solid #2563eb;border-radius:50%;pointer-events:none;animation:ripple .55s ease-out forwards}@keyframes ripple{to{transform:scale(2.4);opacity:0}}';
      const install = () => { document.documentElement.appendChild(s); const c = document.createElement('div'); c.id = '__demo_cursor'; document.documentElement.appendChild(c); addEventListener('mousemove', e => { c.style.display = 'block'; c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true); addEventListener('mousedown', e => { const r = document.createElement('div'); r.className = '__demo_ripple'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.documentElement.appendChild(r); setTimeout(() => r.remove(), 600); }, true); };
      if (document.documentElement) install(); else addEventListener('DOMContentLoaded', install, { once: true });
    });
    const page = await ctx.newPage(); if (!liveApi) await page.route('http://mock.local/api/**', mockRoute);
    page.on('pageerror', e => console.log(`[${c.id}] PAGE ERROR ${e.message}`));
    const snap = async name => { await page.screenshot({ path: join(control, `${c.id}-${name}.png`) }); };
    const pause = async (name, ms = 1500) => { await snap(name); await sleep(ms); };
    const scrollTo = async selector => { await page.locator(selector).evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'center' })); await sleep(350); };
    await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' }); await page.locator('#service').waitFor();
    await page.locator('#origin').fill('Lima'); await page.locator('#destination').fill('Miraflores');
    await page.getByRole('button', { name: 'Comenzar' }).click(); await page.locator('input[type=file]').first().waitFor();
    if (c.id === 'c1') {
      await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo, 'docs/p4-producto-demo/casos_demo/fotos', c.files[0]));
      await page.getByRole('button', { name: /Agregar otra habitación/ }).click(); await page.locator('select[id^="room-"]').nth(1).selectOption('Cocina');
      await page.locator('input[type=file]').nth(3).setInputFiles(resolve(repo, 'docs/p4-producto-demo/casos_demo/fotos', c.files[1]));
    } else await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo, 'docs/p4-producto-demo/casos_demo/fotos', c.files[0]));
    await pause('fotos', 800); await page.getByRole('button', { name: 'Analizar imágenes' }).click();
    if (c.id === 'c1') {
      await page.getByRole('button', { name: 'Confirmar inventario' }).waitFor({ timeout: 12000 }); await scrollTo('.inventory-list'); await pause('inventario-detectado');
      await page.getByRole('button', { name: 'Confirmar inventario' }).click();
    } else if (c.id === 'c2') {
      await page.getByRole('button', { name: 'Continuar', exact: true }).waitFor({ timeout: 12000 }); await pause('inventario-detectado');
      await page.getByRole('button', { name: 'Continuar', exact: true }).click(); await page.getByRole('button', { name: /Tomar otra foto/ }).click(); await pause('pide-otra-foto');
      await page.getByRole('button', { name: 'Continuar', exact: true }).click(); await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo, 'docs/p4-producto-demo/casos_demo/fotos', c.files[1]));
      await page.getByRole('button', { name: 'Actualizar inventario' }).click(); await page.getByRole('button', { name: 'Confirmar inventario' }).waitFor({ timeout: 12000 }); await page.getByRole('button', { name: 'Confirmar inventario' }).click();
    } else {
      await page.getByRole('button', { name: 'Continuar', exact: true }).waitFor({ timeout: 12000 }); await pause('seis-cajas', 2500);
      await page.getByRole('button', { name: 'Continuar', exact: true }).click(); await page.getByRole('button', { name: /Describir contenido/ }).click(); await page.getByRole('button', { name: 'Continuar', exact: true }).click();
      await page.locator('#description').fill('2 cajas de ropa, 2 de libros, 1 de utensilios de cocina y 1 de varios'); await pause('respuesta-contenido', 2500);
      await page.getByRole('button', { name: 'Actualizar inventario' }).click(); await page.getByRole('button', { name: 'Confirmar inventario' }).waitFor({ timeout: 12000 }); await scrollTo('.editable-inventory'); await pause('inventario-aclarado', 2500); await page.getByRole('button', { name: 'Confirmar inventario' }).click();
    }
    await page.getByRole('button', { name: 'Descargar PDF' }).waitFor({ timeout: 12000 }); await scrollTo('.quote-inventory');
    const quotePause = c.id === 'c3' ? 5000 : c.id === 'c1' ? 3500 : 2400;
    const codePause = c.id === 'c3' ? 4500 : c.id === 'c1' ? 4200 : 2400;
    await pause('cotizacion-final', quotePause);
    await page.getByRole('button', { name: 'Descargar PDF' }).click(); await page.getByRole('button', { name: 'Solicitar servicio' }).click(); await page.getByText('CASO-DEMO-001').waitFor({ timeout: 10000 }); await pause('codigo-caso', codePause);
    await ctx.close(); const video = page.video(), vpath = await video.path(); await rename(vpath, join(out, `${c.id}.webm`)); console.log(`${c.id}: captura terminada`);
  }
} finally { if (browser) await browser.close(); vite.kill(); }

for (const [c, seconds] of [['c1', 15], ['c2', 12], ['c3', 27]]) {
  const src = join(out, `${c}.webm`), dst = join(out, `${c}.mp4`);
  await runFfmpeg(['-i', src, '-vf', 'crop=390:844:0:0,scale=780:1688:flags=lanczos,fps=30,tpad=stop_mode=clone:stop_duration=30', '-t', String(seconds), '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '24', '-pix_fmt', 'yuv420p', dst]);
}
const concat = join(tmp, 'files.txt');
await writeFile(concat, ['c1', 'c2', 'c3'].map(c => `file '${join(out, `${c}.mp4`).replaceAll('\\', '/')}'`).join('\n') + '\n', 'utf8');
await runFfmpeg(['-f', 'concat', '-safe', '0', '-i', concat, '-vf', 'fps=30', '-t', '54', '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '24', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', join(out, 'recorrido_app_real_54s.mp4')]);
console.log('Listo: out/recorrido_app_real_54s.mp4');
