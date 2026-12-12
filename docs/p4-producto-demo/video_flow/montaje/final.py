"""Desde video_flow, python montaje/final.py --voz reutiliza la imagen ya validada."""
from celular_final import *
import argparse, array,time
from concurrent.futures import ThreadPoolExecutor
master=work/'imagen.mp4'
dest=out/'cotiza-carga-flow.mp4'
real=Path('voz/elevenlabs_final')
guide=Path('voz/guia_final')
seconds=107
# Inicio y fin disponibles para cada archivo. Las dos tomas habladas van sincronizadas.
windows=[(8,12),(12,16),(16,22),(22,27),(27,32.5),(33,39),(39,44),(44.45,48.6),
 (48.9,55.2),(55.4,62),(63,69),(69,73.5),(73.5,78),(78,82),(82,86),(86.4,90.5),(91.6,96.8)]
def info(path):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',path]))
def validate(path):
 meta=info(path)
 v=meta['streams'][0]
 assert (v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']))==(1920,1080,'30/1',30*seconds)
 assert abs(float(meta['format']['duration'])-seconds)<.04
 return meta
def picture():
 if not (tmp/'v2f5.mp4').exists():
  for i,(idx,d) in enumerate([(4,4),(3,4),(5,6),(1,4),(2,4),(0,4)]):
   stabilize(idx,d,'rep'+str(i))
   shutil.copyfile(work/f'rep{i}.mp4',tmp/f'v2f{i}.mp4')
 for idx,d,key in [(7,8,'abre'),(8,6,'habla'),(6,3,'sonrie')]:
  if not (work/(key+'.mp4')).exists():stabilize(idx,d,key)
 if not (work/'t15.mp4').exists() or args.pantallas:build()
 im=Image.new('RGB',(1920,1080),navy)
 logo(im,'cotiza_carga_cabecera',1030,960,425)
 logo(im,'equipo_4dotsia_logo',414,960,702)
 im.save(work/'logos.png')
 encode('final/logos',4,'-loop',1,'-framerate',30,'-i',work/'logos.png','-vf','fade=in:d=0.25:color=0x14223b,fade=out:st=3.6:d=0.4,scale=out_color_matrix=bt709','-colorspace','bt709')
 files=[work/'abre.mp4',tmp/'v2f1.mp4',tmp/'v2f0.mp4',tmp/'v2f2.mp4']
 files.extend(work/f't{i}.mp4' for i in range(len(shots)))
 files.extend(tmp/f'v2f{i}.mp4' for i in (3,4,5))
 files.extend(work/(key+'.mp4') for key in ('sonrie','habla','logos'))
 (work/'list.txt').write_text(''.join("file '"+os.path.relpath(p,work).replace(chr(92),'/')+"'\n" for p in files),'utf8')
 run('-f','concat','-safe',0,'-i',work/'list.txt','-c:v','copy',master)
 validate(master)
def audio():
 track=bytearray(96000*seconds)
 used=[]
 def segment(i):
  cam=i in (0,18)
  name=f'{i:02}.mp3'
  f=clips[7 if i==0 else 8] if cam else real/name
  if not cam and (not f.exists() or not f.stat().st_size):f=guide/name
  a,b= ((0,8) if i==0 else (97,103)) if cam else windows[i-1]
  raw=sp.check_output(['ffmpeg','-v','error','-i',f,'-vn','-ar','48000','-ac','1','-f','s16le','-'])
  if not cam:
   blocks=[raw[k:k+960] for k in range(0,len(raw),960)]
   active=[j for j,c in enumerate(blocks) if max(map(abs,array.array('h',c)))>160]
   if not active:raise ValueError('Pista vacía '+name)
   raw=b''.join(blocks[max(0,active[0]-6):active[-1]+12])
  length=len(raw)/96000
  tempo=1 if cam else max(.91 if f.parent==guide else 1,length/(b-a-.26))
  pause=0 if cam else min(1.05 if i in (3,8,17) else .58,(b-a-length/tempo)*.45)
  fx=f'highpass=f=74,atempo={tempo},loudnorm=I=-18:LRA=8:TP=-3,aresample=48000,adelay={round(pause*1000)},apad,atrim=end_sample={round((b-a)*48000)},afade=in:d=0.02,afade=out:st={b-a-.06}:d=0.06'
  data=sp.run(['ffmpeg','-v','error','-f','s16le','-ar','48000','-ac','1','-i','-','-af',fx,'-f','s16le','-'],input=raw,stdout=sp.PIPE,check=True).stdout
  size=round((b-a)*96000)
  assert abs(len(data)-size)<100,(i,len(data),size,fx)
  return round(a*96000),data[:size].ljust(size,b'\0'),f'{a:05.1f}  {f}  x{tempo:.3f}'
 with ThreadPoolExecutor(3) as pool:
  for start,data,label in pool.map(segment,range(19)):
   track[start:start+len(data)]=data
   used.append(label)
   print(label,flush=True)
 (work/'narracion.pcm').write_bytes(track)
 (work/'pistas.txt').write_text('\n'.join(used),'utf8')
def export():
 audio()
 temp=work/'export.mp4'
 opts=['-map','0:v','-map','1:a']
 if args.musica:
  opts=['-i','Carefree.mp3','-filter_complex','[2:a]atrim=duration=88,volume=0.05,afade=in:d=2,afade=out:st=85:d=3,adelay=8000:all=1[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]','-map','0:v','-map','[a]','-metadata','comment=Carefree - Kevin MacLeod (incompetech.com), CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ | Fragmento, fundidos y mezcla.']
 run('-i',master,'-f','s16le','-ar',48000,'-ac',1,'-i',work/'narracion.pcm',*opts,'-c:v','copy','-c:a','aac','-ac',2,'-ar',48000,'-b:a','192k','-metadata','title=Cotiza Carga | 4dotsIA','-movflags','+faststart',temp)
 meta=validate(temp)
 assert meta['streams'][1]['codec_name']=='aac'
 if not args.voz:
  run('-xerror','-i',temp,'-f','null','-')
  ctl=out/'control_final'
  ctl.mkdir(exist_ok=True)
  for j,t in enumerate((3,28,31,36,42,46,56.8,71.9,80,99),1):
   run('-ss',t,'-i',temp,'-frames:v',1,'-q:v',2,ctl/f'{j:02}.jpg')
  run('-i',temp,'-vf','fps=1,scale=320:180,tile=4x7','-q:v',2,work/'sequence%d.jpg')
 try:
  temp.replace(dest)
 except PermissionError:
  # Algunos visores en Windows permiten escribir pero bloquean el cambio de nombre.
  with dest.open('r+b') as target,temp.open('rb') as source:
   shutil.copyfileobj(source,target,1024*1024)
   target.truncate()
  validate(dest)
 (out/'ffprobe_final.json').write_text(json.dumps(meta,indent=2),'utf8')
 shutil.copyfile(work/'pistas.txt',out/'voces_final.txt')
if __name__=='__main__':
 parser=argparse.ArgumentParser()
 for flag in ['voz','musica','pantallas']:parser.add_argument('--'+flag,action='store_true')
 args=parser.parse_args()
 t=time.monotonic()
 if not args.voz or not master.exists():picture()
 validate(master)
 export()
 print(dest,round(time.monotonic()-t,2),'s')




