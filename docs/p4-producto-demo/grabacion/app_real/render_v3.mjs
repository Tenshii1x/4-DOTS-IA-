import { chromium } from 'playwright';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const dir='out_render_'+Date.now();
await mkdir(dir,{recursive:true});
const health=await fetch('https://cotiza-carga-api.onrender.com/health',{signal:AbortSignal.timeout(65000)});
if(!health.ok)throw Error('Health HTTP '+health.status);
console.log(await health.json());
const browser=await chromium.launch({headless:true});
const ctx=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true,locale:'es-PE'});
const page=await ctx.newPage(),cdp=await ctx.newCDPSession(page);
page.setDefaultTimeout(65000);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const snap=async(name,y=0)=>{await sleep(700);await page.evaluate(()=>document.fonts.ready);
let scale=1;
for(let i=0;i<2;i++){
const {data}=await cdp.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y,width:390,height:844,scale}});
const png=Buffer.from(data,'base64');
if(png.readUInt32BE(16)===1170 && png.readUInt32BE(20)===2532)return writeFile(dir+'/'+name+'.png',png);
scale=1170/png.readUInt32BE(16);
}throw Error('Resolución inesperada')};
const btn=name=>page.getByRole('button',{name,exact:true}),click=name=>btn(name).click(),body=()=>page.locator('body').innerText(),loc=s=>page.locator(s);
try {
 await page.goto('https://cotiza-carga.onrender.com/',{waitUntil:'domcontentloaded'});
 await loc('#s1-origin').fill('Lima');
 await loc('#s1-destination').fill('Miraflores');
 await loc('#s1-distance').fill('12');
 await snap('inicio');
 await click('Comenzar');
 await loc('input[type=file]').nth(1).setInputFiles(resolve('../../casos_demo/fotos/c3/sala-cajas-01/c3-sala-cajas-01-i1-f01.jpg'));
 await snap('evidencia',260);
 await click('Analizar imágenes');
 await snap('analizando');
 await btn('Continuar').waitFor({timeout:120000});
 await snap('deteccion');
 console.log(await body());
 await click('Continuar');
 await snap('pregunta');
 if(!(await body()).includes('5 cajas cerradas'))throw Error('Revisar la nueva pregunta y ajustar el guion.');
 async function describe(value,name){
  await page.getByRole('button',{name:/Describir/}).click();
  await click('Continuar');
  await loc('#description').fill(value);
  await snap(name);
  await click('Actualizar inventario');
 }
 await describe('2 cajas de ropa, 2 de libros y 1 de utensilios de cocina','respuesta');
 await page.getByText(/Mesa de comedor.*4 personas/).first().waitFor();
 await snap('mesa');
 await describe('Mesa de comedor para 4 personas','respuesta-mesa');
 await btn('Confirmar inventario').waitFor();
 await snap('lista',360);
 await click('Confirmar inventario');
 const pdf=page.getByText(/Abrir o descargar PDF/);
 await pdf.waitFor();
 await snap('total',300);
 const [download]=await Promise.all([page.waitForEvent('download'),pdf.click()]);
 try {
  execFileSync('python',['-c',`import sys,pymupdf as pdf
doc=pdf.open(stream=sys.stdin.buffer.read(),filetype='pdf')
doc[0].get_pixmap(matrix=pdf.Matrix(3,3),clip=pdf.Rect(28,32,584,601)).save(sys.argv[1])`,dir+'/documento.png'],{input:await readFile(await download.path())});
 }finally{await download.delete()}
 console.log(dir);
}finally{await browser.close()}
