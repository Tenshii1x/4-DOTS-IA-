from tarjetas_v2 import cards,closing
from flow_v2 import scenes,reference
from mezcla_v2 import *
import argparse,json
def probe(file):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name,width,height,r_frame_rate,nb_frames,sample_rate,duration:format=duration,size','-of','json',file]))
def validate(file,seconds):
 info=probe(file)
 v=info['streams'][0]
 if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'],int(v['nb_frames']))!=(1920,1080,'h264','30/1',30*seconds) or abs(float(info['format']['duration'])-seconds)>.04:
  raise ValueError(info)
 return info
def finish():
 video=tmp/'imagen_v2.mp4'
 if not args.voz or not video.exists():
  if not (tmp/'v2f0.mp4').exists() or args.todo:scenes()
  if not (tmp/'v2end.mp4').exists() or args.todo:closing()
  if not Path('recorrido_v2.mp4').exists() or args.tarjetas:cards()
  validate('recorrido_v2.mp4',50)
  # Normalizar la base de tiempo también cuando se reemplaza por la grabación desplegada.
  run('-i','recorrido_v2.mp4','-an','-c:v','copy','-video_track_timescale',30000,tmp/'app_v2.mp4')
  files=[f'v2f{i}' for i in range(7)]
  files.insert(3,'app_v2')
  files.append('v2end')
  (tmp/'lista_v2.txt').write_text(''.join(f"file '{f}.mp4'\n" for f in files),'utf8')
  run('-f','concat','-safe',0,'-i',tmp/'lista_v2.txt','-c:v','copy',video)
 validate(video,84)
 if not args.unir:
  voice(args.voz or (not args.guia and any(real.glob('*.mp3'))))
  mix()
 target=out/'cotiza-carga-flow.mp4'
 temp=tmp/'final_v2.mp4'
 credit='Carefree - Kevin MacLeod (incompetech.com), USUAN1400037. CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ | Fragmento, fundidos y mezcla.'
 run('-i',video,'-i',tmp/'mezcla.wav','-c:v','copy','-c:a','aac','-b:a','192k','-ar',48000,'-metadata','title=Cotiza Carga | 4dotsIA','-metadata','comment='+credit,'-movflags','+faststart',temp)
 info=validate(temp,84)
 print(info,flush=True)
 assert info['streams'][1]['codec_name']=='aac'
 run('-xerror','-i',temp,'-f','null','-')
 ctl=out/'control_v2'
 ctl.mkdir(exist_ok=True)
 for i,t in enumerate([2,11,18,22,28,39,45,56,62,78],1):
  run('-ss',t,'-i',temp,'-frames:v',1,'-q:v',2,ctl/f'{i:02}-{t}s.jpg')
 if not (out/'cotiza-carga-flow_v1.mp4').exists():raise FileNotFoundError('Falta la copia de la v1')
 temp.replace(target)
 (out/'ffprobe_v2.json').write_text(json.dumps(info,indent=2),'utf8')
if __name__=='__main__':
 ap=argparse.ArgumentParser()
 g=ap.add_mutually_exclusive_group()
 for x in ['voz','guia','unir']:g.add_argument('--'+x,action='store_true')
 ap.add_argument('--todo',action='store_true')
 ap.add_argument('--tarjetas',action='store_true')
 args=ap.parse_args()
 if args.voz and (args.todo or args.tarjetas):ap.error('--voz solo cambia la narración')
 if args.todo:reference()
 finish()
