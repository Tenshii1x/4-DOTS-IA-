"""Desde video_flow, python montaje/final.py --voz reutiliza la imagen ya validada."""
from celular_final import *
import argparse, array,time
from concurrent.futures import ThreadPoolExecutor
master=work/'imagen_cierre.mp4'
dest=out/'cotiza-carga-flow.mp4'
real=Path('voz/elevenlabs_final')
guide=Path('voz/guia_final')
camera=70.7
card=round(camera+6,1)
seconds=round(card+5,1)
# Lucía empieza a hablar a los 1,29 s. La frase 16 puede terminar
# sobre su primera mirada, sin desplazar la voz sincronizada.
sync_start=round(camera+.6,1)
# Inicio y fin disponibles para cada archivo. Las dos tomas habladas van sincronizadas.
# Ventanas ajustadas a la duración real de cada frase de ElevenLabs (sin huecos largos).
windows=[(8,11.4),(11.4,14.6),(14.6,18.2),(18.2,21.8),(21.8,26.6),(26.6,31.3),(31.3,36),(36,39.3),
 (39.3,43.6),(43.6,49),(49,53.8),(53.8,57.7),(57.7,61.2),(61.2,64.7),(64.7,68.4),(68.4,sync_start)]
CORTES=[('v2f1',3.4),('v2f0',3.2),('v2f2',3.6)]
def info(path):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',path]))
def validate(path):
 meta=info(path)
 v=meta['streams'][0]
 assert (v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']))==(1920,1080,'30/1',round(30*seconds))
 assert abs(float(meta['format']['duration'])-seconds)<.04
 return meta
def camioneta():
 # Encuadre subpíxel con el borde derecho fijo para conservar la caja completa.
 run('-ss',.4,'-i',tmp/'v2f3.mp4','-frames:v',1,work/'calle.png')
 base=Image.open(work/'calle.png').convert('RGB')
 frames=66
 with sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
    '-s','1920x1080','-r','30','-i','-','-vf','scale=out_color_matrix=bt709',
    '-colorspace','bt709','-pix_fmt','yuv420p','-c:v','libx264','-crf','16',
    '-preset','veryfast','-video_track_timescale','30000',work/'calle.mp4'],stdin=sp.PIPE) as enc:
  for i in range(frames):
   t=i/(frames-1)
   z=1/(1+.105*t*t*(3-2*t))
   frame=base.transform(base.size,Image.Transform.AFFINE,
    (z,0,1920*(1-z),0,z,555*(1-z)),Image.Resampling.BICUBIC)
   enc.stdin.write(frame.tobytes())
 if enc.returncode:raise RuntimeError('Error al renderizar la camioneta')

def carga():
 # En la pared libre, por encima del sofá y a la izquierda de la lámpara.
 f=font(40)
 label='Camioneta 10 pies · 2 ayudantes · '
 price='US$ 70–100'
 width=round(f.getlength(label+price))+76
 badge=Image.new('RGBA',(width,100))
 dr=ImageDraw.Draw(badge)
 dr.rounded_rectangle((0,0,width-1,99),23,fill=(15,29,51,247))
 dr.text((38,47),label,font=f,anchor='lm',fill='white')
 dr.text((38+f.getlength(label),47),price,font=f,anchor='lm',fill=orange)
 badge.save(work/'resultado.png')
 vf=("[1:v]format=rgba,fade=in:st=0.3:d=0.36:alpha=1,fade=out:st=3:d=0.26:alpha=1[tag];"
     "[0:v][tag]overlay=96:'86+32*pow(1-clip((t-0.3)/0.4,0,1),3)':shortest=1")
 encode('final/carga',3.8,'-i',tmp/'v2f4.mp4','-loop',1,'-framerate',30,
        '-i',work/'resultado.png','-filter_complex',vf,'-colorspace','bt709')

def tarjeta():
 # Igualar el azul del PNG de cabecera, que no tiene canal alfa.
 bg=Image.new('RGB',(1920,1080),'#13213c')
 bg.save(work/'fondo.png')
 logo(bg,'cotiza_carga_cabecera',1020,960,408)
 bg.save(work/'marca.png')
 text=Image.new('RGBA',bg.size)
 dr=ImageDraw.Draw(text)
 dr.text((960,625),'https://cotiza-carga.onrender.com',font=font(61),anchor='mm',fill='#f9fbff')
 dr.text((960,745),'4dotsIA · Deskathon 2026',font=ImageFont.truetype('segoeui.ttf',43),anchor='mm',fill='#bccde2')
 text.save(work/'demo.png')
 inputs=[]
 for key in ('fondo','marca','demo'):
  inputs.extend(['-loop',1,'-framerate',30,'-i',work/(key+'.png')])
 vf=("[1:v]format=rgba,fade=in:d=0.5:alpha=1[l];"
     "[2:v]format=rgba,fade=in:st=0.28:d=0.4:alpha=1[d];"
     "[0:v][l]overlay=0:'44*pow(1-clip(t/0.65,0,1),3)':format=rgb[b];"
     "[b][d]overlay=0:0:format=rgb,scale=out_color_matrix=bt709,format=yuv420p")
 encode('final/tarjeta',seconds-card,*inputs,'-filter_complex',vf,'-colorspace','bt709')

def picture():
 for i,(idx,d) in enumerate([(4,4),(3,4),(5,6),(1,4),(2,4)]):
  if not (tmp/f'v2f{i}.mp4').exists():
   stabilize(idx,d,'rep'+str(i))
   shutil.copyfile(work/f'rep{i}.mp4',tmp/f'v2f{i}.mp4')
 for idx,d,key in [(7,8,'abre'),(8,6,'habla')]:
  if not (work/(key+'.mp4')).exists():stabilize(idx,d,key)
 if not (work/'t15.mp4').exists() or args.pantallas:build()
 camioneta()
 carga()
 tarjeta()
 for key,d in CORTES:encode('final/corte_'+key,d,'-i',tmp/(key+'.mp4'))
 files=[work/'abre.mp4',*(work/f'corte_{k}.mp4' for k,_ in CORTES)]
 files.extend(work/f't{i}.mp4' for i in range(len(shots)))
 files.extend(work/(key+'.mp4') for key in ('calle','carga','habla','tarjeta'))
 (work/'list.txt').write_text(''.join("file '"+os.path.relpath(p,work).replace(chr(92),'/')+"'\n" for p in files),'utf8')
 run('-f','concat','-safe',0,'-i',work/'list.txt','-c:v','copy',master)
 validate(master)
def audio():
 track=bytearray(round(96000*seconds))
 used=[]
 def segment(i):
  cam=i in (0,18)
  name=f'{i:02}.mp3'
  f=clips[7 if i==0 else 8] if cam else real/name
  if not cam and (not f.exists() or not f.stat().st_size):f=guide/name
  a,b= ((0,8) if i==0 else (sync_start,card)) if cam else windows[i-1]
  raw=sp.check_output(['ffmpeg','-v','error','-i',f,'-vn','-ar','48000','-ac','1','-f','s16le','-'])
  if i==18:raw=raw[round((sync_start-camera)*48000)*2:]
  if not cam:
   blocks=[raw[k:k+960] for k in range(0,len(raw),960)]
   active=[j for j,c in enumerate(blocks) if max(map(abs,array.array('h',c)))>160]
   if not active:raise ValueError('Pista vacía '+name)
   raw=b''.join(blocks[max(0,active[0]-6):active[-1]+12])
  length=len(raw)/96000
  speed=(.87 if i in (14,15,16) else .91) if f.parent==guide else 1
  tempo=1 if cam else max(speed,length/(b-a-.26))
  pause=0 if cam else min(1.05 if i in (3,8) else .58,(b-a-length/tempo)*.45)
  if i in (15,16):pause=(b-a-length/tempo)*.53
  fx=f'highpass=f=74,atempo={tempo},loudnorm=I=-18:LRA=8:TP=-3,aresample=48000,adelay={round(pause*1000)},apad,atrim=end_sample={round((b-a)*48000)},afade=in:d=0.02,afade=out:st={b-a-.06}:d=0.06'
  data=sp.run(['ffmpeg','-v','error','-f','s16le','-ar','48000','-ac','1','-i','-','-af',fx,'-f','s16le','-'],input=raw,stdout=sp.PIPE,check=True).stdout
  size=round((b-a)*96000)
  assert abs(len(data)-size)<100,(i,len(data),size,fx)
  return round(a*96000),data[:size].ljust(size,b'\0'),f'{a:05.1f}  {f}  x{tempo:.3f}'
 with ThreadPoolExecutor(3) as pool:
  # Se omite la frase 17 junto con la toma de la sala.
  for start,data,label in pool.map(segment,[0,*range(1,len(windows)+1),18]):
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
  for j,t in enumerate((3,10,20,28,34,41,51,56,67,79),1):
   run('-ss',t,'-i',temp,'-frames:v',1,'-q:v',2,ctl/f'{j:02}.jpg')
  run('-i',temp,'-vf','fps=1,scale=320:180,tile=4x7','-q:v',2,work/'sequence%d.jpg')
 ctl=out/'control_cierre'
 ctl.mkdir(exist_ok=True)
 for t in range(60,int(seconds),2):
  run('-ss',t,'-i',temp,'-frames:v',1,'-q:v',2,ctl/f'{t:03}s.jpg')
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




