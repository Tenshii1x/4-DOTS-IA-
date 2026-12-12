import { chromium } from 'playwright';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const dir='out_final_'+Date.now();
await mkdir(dir,{recursive:true});
const health=await fetch('https://cotiza-carga-api.onrender.com/health',{signal:AbortSignal.timeout(65000)});
if(!health.ok)throw Error('Health HTTP '+health.status);
console.log(await health.json());
const browser=await chromium.launch({headless:true});
const ctx=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true,locale:'es-PE'});
const page=await ctx.newPage(),cdp=await ctx.newCDPSession(page);
page.setDefaultTimeout(65000);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
console.log(dir)
let n=0, real=false;
page.on('response',async r=>{
 if(!r.url().includes('/api/')||r.request().method()==='OPTIONS')return;
 const id=++n;
 try{
 const text=await r.text();
 if(text.startsWith('%PDF'))return;
 await writeFile(dir+'/'+id+'.json',text);
 console.log(id,r.url(),r.status(),text.slice(0,350));
 if(r.url().endsWith('/analizar') && /"simulado"\s*:\s*false/.test(text))real=true
 }catch(e){console.error(e)}
});
const snap=async name=>{
 await sleep(name==='analizando'?150:750);
 await page.evaluate(()=>document.fonts.ready);
 const h=await page.evaluate(()=>{window.scrollTo({top:0,behavior:'instant'});return Math.max(844,document.documentElement.scrollHeight)});
 await sleep(120);
 let scale=1;
 for(let i=0;i<2;i++){
 const {data}=await cdp.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width:390,height:h,scale}});
 const png=Buffer.from(data,'base64');
 if(png.readUInt32BE(16)===1170){await writeFile(dir+'/'+name+'.png',png);console.log(name,h);return}
 scale=1170/png.readUInt32BE(16);
 }throw Error('Resolución inesperada')
};
const btn=name=>page.getByRole('button',{name,exact:true}),click=name=>btn(name).click(),body=()=>page.locator('body').innerText(),loc=s=>page.locator(s);
async function describe(value,name){
 await page.getByRole('button',{name:/Describir/}).click();
 await click('Continuar');
 await loc('#description').fill(value);
 await snap(name);
 await click('Actualizar inventario');
 await sleep(3500);
}
async function pdf(){
 const [download]=await Promise.all([page.waitForEvent('download'),page.getByText(/Abrir o descargar PDF/).click()]);
 await download.saveAs(dir+'/cotizacion.pdf');
}
try{
 await page.goto('https://cotiza-carga.onrender.com/',{waitUntil:'domcontentloaded'});
 await loc('#s1-origin').fill('Lima');
 await loc('#s1-destination').fill('Miraflores');
 await loc('#s1-distance').fill('12');
 await snap('inicio');
 await click('Comenzar');
 await loc('input[type=file]').nth(1).setInputFiles(resolve('../maqueta/datos/fotos/c3/sala-cajas-01/c3-sala-cajas-01-i'+(process.argv[2]||1)+'-f01.jpg'));
 await snap('evidencia');
 await click('Analizar imágenes');
 await snap('analizando');
 await btn('Continuar').waitFor({timeout:120000});
 await snap('deteccion');
 console.log(await body(),real);
 if(!real)throw Error('No se verificó simulado false');
 await click('Continuar');
 await snap('pregunta');
 console.log(await body());
 for(let i=1;i<=30;i++){
 let cmd;
 while(!cmd){try{cmd=JSON.parse(await readFile(dir+'/step'+i+'.json','utf8'))}catch{await sleep(500)}}
 if(cmd[0]==='fin')break;
 try{
 for(const [act,...args] of cmd)await ({describe,click,pdf,snap,sleep})[act](...args);
 }catch(e){console.error(e)}
 console.log(await body());
 }
}finally{await browser.close()}

