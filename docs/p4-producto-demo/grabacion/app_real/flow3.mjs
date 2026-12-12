import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mockRoute } from './mock.mjs';

const dir = dirname(fileURLToPath(import.meta.url));
const repo = resolve(dir, '../../../..');
const front = 'C:/Users/Usuario/Projects/4-DOTS-IA-frontend-demo/frontend';
const control=join(dir,'out_flow3','control');
await mkdir(control,{recursive:true});
const vite=spawn(process.execPath,[join(front,'node_modules/vite/bin/vite.js'),'--port','5197','--strictPort','--host','127.0.0.1'],{
  cwd:front,env:{...process.env,VITE_API_BASE_URL:'http://mock.local/api'},windowsHide:true
});
let browser;
const sleep = ms => new Promise(r => setTimeout(r, ms));
try {
  for (let i = 0; i < 60; i++) { try { if ((await fetch('http://127.0.0.1:5197')).ok) break; } catch {} await sleep(500); }
  browser = await chromium.launch({ headless: true });
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, locale: 'es-PE' });
    const page = await ctx.newPage(); await page.route('http://mock.local/api/**', mockRoute);
    page.on('pageerror', e => console.log(`[c3] PAGE ERROR ${e.message}`));
    const cdp=await ctx.newCDPSession(page);
    const snap = async name => {
      await page.evaluate(()=>document.fonts.ready);
      let scale=1;
      for(let attempt=0;attempt<2;attempt++){
        const y=name==='pdf'?100:name==='fotos'?36:0;
        const {data}=await cdp.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y,width:390,height:844,scale}});
        const png=Buffer.from(data,'base64');
        if(png.readUInt32BE(16)===1170 && png.readUInt32BE(20)===2532) return writeFile(join(control,name+'.png'),png);
        scale=1170/png.readUInt32BE(16);
      }
      throw Error('Resolución inesperada');
    };
    const pause = async (name) => { await sleep(750); await snap(name); };
    const scrollTo = async selector => { await page.locator(selector).evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'center' })); await sleep(350); };
    await page.goto('http://127.0.0.1:5197', { waitUntil: 'domcontentloaded' }); await page.locator('#service').waitFor();
    await page.locator('#origin').fill('Lima'); await page.locator('#destination').fill('Miraflores');
    await page.getByRole('button', { name: 'Comenzar' }).click(); await page.locator('input[type=file]').first().waitFor();
    await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo,'docs/p4-producto-demo/casos_demo/fotos/c3/sala-cajas-01/c3-sala-cajas-01-i1-f01.jpg'));
    await pause('fotos'); await page.getByRole('button', { name: 'Analizar imágenes' }).click();
      await page.getByRole('button', { name: 'Continuar', exact: true }).waitFor({ timeout: 12000 }); await pause('seis-cajas');
      await page.getByRole('button', { name: 'Continuar', exact: true }).click(); await pause('pregunta'); await page.getByRole('button', { name: /Describir contenido/ }).click(); await page.getByRole('button', { name: 'Continuar', exact: true }).click();
      await page.locator('#description').fill('2 cajas de ropa, 2 de libros, 1 de utensilios de cocina y 1 de varios'); await pause('respuesta-contenido');
      await page.getByRole('button', { name: 'Actualizar inventario' }).click(); await page.getByRole('button', { name: 'Confirmar inventario' }).waitFor({ timeout: 12000 }); await scrollTo('.editable-inventory'); await pause('inventario-aclarado'); await page.getByRole('button', { name: 'Confirmar inventario' }).click();
    await page.getByRole('button', { name: 'Descargar PDF' }).waitFor({ timeout: 12000 }); await scrollTo('.quote-inventory');
    await pause('cotizacion-final');
    const pdf=page.getByRole('button',{name:'Descargar PDF'});
    await pdf.click();
    await pdf.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    await pause('pdf');
    console.log(await pdf.boundingBox());
    await page.getByRole('button',{name:'Solicitar servicio'}).click();
    await page.getByText('CASO-DEMO-001').waitFor({timeout:10000});
    await page.evaluate(()=>scrollTo({top:0,behavior:'instant'}));
    await pause('codigo-caso');
    await ctx.close(); 
  }
} finally { if (browser) await browser.close(); vite.kill(); }
