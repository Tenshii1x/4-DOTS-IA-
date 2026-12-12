from render import *
import asyncio,edge_tts
lines=[x.strip('|').split('|') for x in Path('voz/FRASES_ELEVENLABS.md').read_text('utf8').splitlines() if x.startswith('| ') and x[2].isdigit()]
script=[(f.strip(),int(d),t.strip()) for n,f,d,t in lines]
assert len(script)==17
guide=Path('voz/guia_v2')
real=Path('voz/elevenlabs')
async def make():
 guide.mkdir(exist_ok=True);real.mkdir(exist_ok=True)
 for f,d,t in script:
  dest=guide/f
  if dest.exists() and dest.stat().st_size:continue
  for retry in range(3):
   try:
    await edge_tts.Communicate(t.replace('PDF','pe de efe'),'es-PE-CamilaNeural',rate='-3%',pitch='-12Hz').save(str(dest))
    print(f,flush=True);break
   except Exception:
    if retry==2:raise
    await asyncio.sleep(1)
if __name__=='__main__':asyncio.run(make())
