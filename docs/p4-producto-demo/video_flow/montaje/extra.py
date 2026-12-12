from pathlib import Path
import subprocess as sp,asyncio,edge_tts,os
os.chdir(Path(__file__).parent)
for i,t in enumerate(['Elijo la sala, subo la foto y toco Analizar imágenes.','El agente revisa qué cosas voy a llevar.','Mira lo que encontró.']):
 asyncio.run(edge_tts.Communicate(t,'es-PE-CamilaNeural',rate='+4%').save(f'voz/alt{5 if not i else 6}-{i or 1}.mp3'))
for f in Path('voz').glob('*'):print(f,sp.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv',f]).decode().strip())
