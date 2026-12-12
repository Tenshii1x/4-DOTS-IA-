from pathlib import Path
import asyncio,edge_tts,os
os.chdir(Path(__file__).parent)
Path('voz').mkdir(exist_ok=True)
async def main():
 for i,line in enumerate([l for l in Path('../GUION_RECOMENDADO.md').read_text('utf8').splitlines() if l.startswith('| 0')][1:17],2):
  for j,t in enumerate(line.split('|')[3].strip().split('. '),1):
   if not t.endswith(('.','?','…')):t+='.'
   f=Path(f'voz/{i:02}-{j}.mp3')
   print(f,t,flush=True)
   if not f.exists() or not f.stat().st_size:await edge_tts.Communicate(t,'es-PE-CamilaNeural',rate='+4%').save(str(f))
asyncio.run(main())
