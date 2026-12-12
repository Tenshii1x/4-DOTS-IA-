import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { mkdir, readdir, rename, rm } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mockRoute } from './mock.mjs';

const dir = dirname(fileURLToPath(import.meta.url));
const repo = resolve(dir, '../../../..');
const front = 'C:/Users/Usuario/Projects/4-DOTS-IA-frontend-demo/frontend';
const out = join(dir, 'out'), tmp = join(dir, '.tmp');
await rm(out,{recursive:true,force:true}); await rm(tmp,{recursive:true,force:true}); await mkdir(out,{recursive:true}); await mkdir(tmp,{recursive:true});
const vite = spawn('npm.cmd',['run','dev','--','--host','127.0.0.1'],{cwd:front,env:{...process.env,VITE_API_BASE_URL:'http://mock.local/api'},stdio:'ignore',windowsHide:true,shell:true});
let browser;
try {
  for(let i=0;i<60;i++){ try{const r=await fetch('http://127.0.0.1:5173');if(r.ok)break;}catch{} await new Promise(r=>setTimeout(r,500)); }
  browser=await chromium.launch({headless:true});
  const cases=[
    {id:'c1',files:['c1/sala-01/c1-sala-01-i1-f01.jpg','c1/cocina-01/c1-cocina-01-i1-f01.jpg']},
    {id:'c2',files:['c2/dormitorio-01/c2-dormitorio-01-i1-f01.jpg','c2/dormitorio-01/c2-dormitorio-01-i2-f01.jpg']},
    {id:'c3',files:['c3/sala-cajas-01/c3-sala-cajas-01-i1-f01.jpg']},
  ];
  for(const c of cases){
    const ctx=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true,locale:'es-PE',recordVideo:{dir:tmp,size:{width:780,height:1688}}});
    await ctx.addInitScript(() => { const add=()=>{if(document.getElementById('__demo_cursor'))return;const s=document.createElement('style');s.textContent='#__demo_cursor{position:fixed;z-index:2147483647;left:0;top:0;width:22px;height:22px;margin:-11px;border-radius:50%;background:rgba(37,99,235,.25);border:2px solid #2563eb;box-shadow:0 2px 7px #0005;pointer-events:none;display:none}.__demo_ripple{position:fixed;z-index:2147483646;width:26px;height:26px;margin:-13px;border:2px solid #2563eb;border-radius:50%;pointer-events:none;animation:ripple .55s ease-out forwards}@keyframes ripple{to{transform:scale(2.4);opacity:0}}';document.documentElement.appendChild(s);const c=document.createElement('div');c.id='__demo_cursor';document.documentElement.appendChild(c);addEventListener('mousemove',e=>{c.style.display='block';c.style.left=e.clientX+'px';c.style.top=e.clientY+'px'},true);addEventListener('mousedown',e=>{const r=document.createElement('div');r.className='__demo_ripple';r.style.left=e.clientX+'px';r.style.top=e.clientY+'px';document.documentElement.appendChild(r);setTimeout(()=>r.remove(),600)},true)};if(document.documentElement)add();else addEventListener('DOMContentLoaded',add,{once:true}); });
    const page=await ctx.newPage(); await page.route('http://mock.local/api/**',mockRoute);
    page.on('pageerror',e=>console.log(`[${c.id}] PAGE ERROR ${e.message}`));
    await page.goto('http://127.0.0.1:5173',{waitUntil:'domcontentloaded'}); await page.locator('#service').waitFor();
    await page.locator('#origin').pressSequentially('Lima',{delay:70}); await page.waitForTimeout(500); await page.locator('#destination').pressSequentially('Miraflores',{delay:70}); await page.waitForTimeout(500);
    await page.getByRole('button',{name:'Comenzar'}).click(); await page.locator('input[type=file]').first().waitFor();
    if(c.id==='c1'){
      await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo,'docs/p4-producto-demo/casos_demo/fotos',c.files[0]));
      await page.getByRole('button',{name:/Agregar otra habitación/}).click(); await page.locator('select[id^="room-"]').nth(1).selectOption('Cocina');
      const ins=page.locator('input[type=file]'); await ins.nth(3).setInputFiles(resolve(repo,'docs/p4-producto-demo/casos_demo/fotos',c.files[1]));
    } else await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo,'docs/p4-producto-demo/casos_demo/fotos',c.files[0]));
    await page.screenshot({path:join(out,`${c.id}-evidencia.png`)});
    await page.getByRole('button',{name:'Analizar imágenes'}).click();
    if(c.id==='c1'){
      await page.getByRole('button',{name:'Confirmar inventario'}).waitFor({timeout:15000});
      await page.screenshot({path:join(out,'c1-inventario.png')}); await page.waitForTimeout(600); await page.getByRole('button',{name:'Confirmar inventario'}).click();
    }else if(c.id==='c2'){
      await page.getByRole('button',{name:'Continuar',exact:true}).waitFor({timeout:15000}); await page.screenshot({path:join(out,'c2-deteccion-pendiente.png')}); await page.getByRole('button',{name:'Continuar',exact:true}).click();
      await page.getByRole('button',{name:/Tomar otra foto/}).click(); await page.screenshot({path:join(out,'c2-pide-otra-foto.png')}); await page.getByRole('button',{name:'Continuar',exact:true}).click();
      await page.locator('input[type=file]').nth(1).setInputFiles(resolve(repo,'docs/p4-producto-demo/casos_demo/fotos',c.files[1])); await page.getByRole('button',{name:'Actualizar inventario'}).click();
      await page.getByRole('button',{name:'Confirmar inventario'}).waitFor({timeout:15000}); await page.getByRole('button',{name:'Confirmar inventario'}).click();
    }else{
      await page.getByRole('button',{name:'Continuar',exact:true}).waitFor({timeout:15000}); await page.screenshot({path:join(out,'c3-cajas-detectadas.png')}); await page.getByRole('button',{name:'Continuar',exact:true}).click();
      await page.getByRole('button',{name:/Describir contenido/}).click(); await page.getByRole('button',{name:'Continuar',exact:true}).click();
      await page.locator('#description').fill('2 cajas de ropa, 2 de libros, 1 de utensilios de cocina y 1 de varios'); await page.waitForTimeout(500); await page.getByRole('button',{name:'Actualizar inventario'}).click();
      await page.getByRole('button',{name:'Confirmar inventario'}).waitFor({timeout:15000}); await page.getByRole('button',{name:'Confirmar inventario'}).click();
    }
    await page.getByRole('button',{name:'Descargar PDF'}).waitFor({timeout:15000}); await page.screenshot({path:join(out,`${c.id}-cotizacion.png`)});
    await page.waitForTimeout(700); await page.getByRole('button',{name:'Descargar PDF'}).click(); await page.waitForTimeout(350); await page.getByRole('button',{name:'Solicitar servicio'}).click();
    await page.getByText('CASO-DEMO-001').waitFor({timeout:10000}); await page.screenshot({path:join(out,`${c.id}-solicitud.png`)}); await page.waitForTimeout(700);
    await ctx.close();
    const video=page.video(); const vpath=await video.path(); const dest=join(out,`${c.id}.webm`); await rename(vpath,dest);
    console.log(`${c.id}: recorrido completo`);
  }
} finally { if(browser) await browser.close(); vite.kill(); }

for(const [c,speed] of [['c1','1.09'],['c2','1.215'],['c3','1.42']]){
 const src=join(out,`${c}.webm`), dst=join(out,`${c}.mp4`);
 const ff=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-i',src,'-vf',`crop=390:844:0:0,scale=780:1688:flags=lanczos,setpts=${speed}*PTS,fps=30`,'-an','-c:v','libx264','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p',dst],{stdio:'inherit',windowsHide:true});
 await new Promise((res,rej)=>{ff.on('exit',x=>x===0?res():rej(Error(`ffmpeg ${x}`)));});
}
const concat=join(tmp,'files.txt');
const {writeFile}=await import('node:fs/promises'); await writeFile(concat,[...['c1','c2','c3'].map(c=>`file '${join(out,`${c}.mp4`).replaceAll('\\','/')}'`),''].join('\n'),'utf8');
const ff=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',concat,'-vf','setpts=0.964*PTS,fps=30','-an','-c:v','libx264','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',join(out,'recorrido_app_real.mp4')],{stdio:'inherit',windowsHide:true});
await new Promise((res,rej)=>{ff.on('exit',x=>x===0?res():rej(Error(`ffmpeg ${x}`)));});
console.log('Listo: grabacion/app_real/out/recorrido_app_real.mp4');
