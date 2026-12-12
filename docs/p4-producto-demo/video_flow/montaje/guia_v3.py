from guia_v2 import *
import shutil
guide3=Path('voz/guia_v3')
changes={
 5:'En esta demostración aparecen un sofá, una mesa, un televisor y cinco cajas.',
 7:'Llevo dos cajas de ropa, dos de libros y una de utensilios de cocina.',
 8:'Aclaro que la mesa es para cuatro. Reviso la lista y confirmo.',
 9:'La carga ocupa algo más de tres metros cúbicos y pesa unos doscientos treinta kilos.',
 10:'Me recomienda una camioneta de diez pies y dos ayudantes.',
 11:'Para este traslado, el precio estimado es de setenta a cien dólares.',
 12:'Descargo la cotización en PDF.',
 13:'Con este código sigo mi caso.',
 15:'Las cajas van junto al sofá.',
}
script3=[(f,d,changes.get(i,t)) for i,(f,d,t) in enumerate(script,1)]
async def generate():
 guide3.mkdir(exist_ok=True)
 for i,(f,d,t) in enumerate(script3,1):
  path=guide3/f
  if i not in changes:
   shutil.copyfile(guide/f,path)
   continue
  if path.exists() and path.stat().st_size:continue
  for attempt in range(3):
   try:
    await edge_tts.Communicate(t.replace('PDF','pe de efe'),'es-PE-CamilaNeural',rate='-3%',pitch='-12Hz').save(str(path))
    print(f,flush=True)
    break
   except Exception:
    if attempt==2:raise
    await asyncio.sleep(2)
if __name__=='__main__':asyncio.run(generate())
