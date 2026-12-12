"""Desde video_flow ejecutar python -B montaje/final_mejorado.py.
Usa las capturas, los clips estabilizados y el PCM originales de cache/final, en solo lectura.
"""
from pathlib import Path
import subprocess as sp
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import celular_final as cell

src = Path('cache/final')
work = Path('revision_mejorado')
work.mkdir(exist_ok=True)
cell.work = work
out = Path('../out')
dest = out/'cotiza-carga-flow_mejorado.mp4'
ctl = out/'control_mejorado'
font = cell.font
run = cell.run
X,Y,W,H = cell.X,cell.Y,cell.W,cell.H
fps = 30
at = [17,20.2,21.7,24.6,25.6,28.9,33.2,36.1,37.3,38.5,41.3,45.8,50.2,53.7,54.9,56.8,59.9]
cuts = [11.4,14.6,18.2,21.8,26.6,31.3,36,39.3,53.8,57.7,61.2,64.7]
duration = round(81.7-.4*len(cuts),1)
assert at[-1] == round(duration-17,1)
def ease(x):
 x=max(0,min(1,x))
 return x*x*(3-2*x)
def textline(dr,x,y,txt,size,color,limit=860,anchor='ls',regular=False):
 def face(n):return ImageFont.truetype('segoeui.ttf',n) if regular else font(n)
 while face(size).getlength(txt)>limit:size-=1
 dr.text((x,y),txt,font=face(size),fill=color,anchor=anchor)

def title(bg,i):
 b=bg.copy()
 dr=ImageDraw.Draw(b)
 _,name,stage,caption,*_=cell.shots[i]
 for j in range(4):
  x=144+162*j
  dr.rounded_rectangle((x,894,x+146,901),4,fill=cell.orange if j<stage else '#43536b')
 section=['TRASLADO','INVENTARIO','ESTIMACIÓN','SEGUIMIENTO'][stage-1]
 section={3:'ANÁLISIS DE LA FOTO',4:'EL AGENTE DETECTA',5:'EL AGENTE PREGUNTA',6:'MI RESPUESTA',
          10:'EL AGENTE ESTIMA',11:'EL AGENTE RECOMIENDA',12:'PRECIO ESTIMADO'}.get(i,section)
 textline(dr,144,392,section,33,cell.orange)
 caption={3:'El agente|analiza la foto',4:'Un sofá, una|lámpara y|cuatro cajas',5:'¿Qué hay en|las cajas?',
          11:'Camioneta de|10 pies y dos|ayudantes',12:'Entre US$ 70|y US$ 100'}.get(i,caption)
 lines=caption.split('|')
 size=110
 while max(font(size).getlength(t) for t in lines)>840:size-=1
 for j,t in enumerate(lines):
  textline(dr,140,514+j*(size+7),t,size,'#f9fbff' if j==0 else '#ffab71')
 detail={0:'El agente reconoce, pregunta y cotiza.',5:'El peso influye en el precio.',12:'Sujeto a confirmación del servicio.'}.get(i)
 if detail:textline(dr,144,759,detail,46,'#d9e8fa',860,regular=True)
 return b

def detail_card(img,box):
 tile=img.crop(box)
 tile=tile.resize((786,round(786*tile.height/tile.width)),Image.Resampling.LANCZOS)
 w,h=tile.size
 mask=Image.new('L',(w,h))
 ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),25,fill=255)
 tile.putalpha(mask)
 ImageDraw.Draw(tile).rounded_rectangle((0,0,w-1,h-1),25,outline='#ff9958',width=5)
 return tile

def app_frames(indices):
 bg=cell.base()
 mask=Image.open(work/'mask.png')
 for i in indices:
  b=title(bg,i)
  img=Image.open(src/f's{i}.png').convert('RGB')
  d=round(at[i+1]-at[i],2)
  _,name,_,_,start,end,delay,travel=cell.shots[i]
  if i==9:delay,travel=.12,2.45
  if i in (4,5):
   start=end=0
   box=(24,455,428,640) if i==4 else (24,368,428,581)
   tile=detail_card(img,box)
   cy=Y+(box[1]+box[3])//2
   shade=Image.new('RGB',(W,H),'#0e2039')
   # Mantener la captura legible alrededor de la ampliación.
  for k in range(round(d*fps)):
   t=k/fps
   y=round((start+(end-start)*ease((t-delay)/travel))*W/390)
   screen=img.crop((0,y,W,y+H))
   frame=b.copy()
   if i in (4,5):
    p=ease((t-.26)/.42)*ease((d-t-.13)/.37)
    if p:screen=Image.blend(screen,shade,.45*p)
   if i in (10,11,12,15):
    a,bottom={10:(654,737),11:(735,823),12:(820,892),15:(890,960)}[i]
    alpha=round(255*ease((t-.18)/.3)*ease((d-t)/.3))
    ImageDraw.Draw(screen,'RGBA').rounded_rectangle((25,a-y,427,bottom-y),16,outline=(243,116,32,alpha),width=4)
   frame.paste(screen,(X,Y),mask)
   if i in (4,5) and p:
    w,h=[round(z*(.52+.48*p)) for z in tile.size]
    z=tile if p==1 else tile.resize((w,h),Image.Resampling.LANCZOS)
    x=round(1424-25*p)-w//2
    top=cy-h//2
    glow=Image.new('L',(w+120,h+120))
    ImageDraw.Draw(glow).rounded_rectangle((60,68,w+60,h+68),25,fill=round(130*p))
    frame.paste((3,10,24),(x-60,top-60,x+w+60,top+h+60),glow.filter(ImageFilter.GaussianBlur(17)))
    frame.paste(z,(x,top),z.getchannel('A').point(lambda v:round(v*p)))
   yield i,k,frame

def card():
 layer=Image.new('RGBA',(1920,1080))
 dr=ImageDraw.Draw(layer)
 textline(dr,960,614,'https://cotiza-carga.onrender.com',61,'#f9fbff',1600,'mm')
 textline(dr,960,721,'También disponible como panel de Deska',48,'#ffab71',1600,'mm')
 textline(dr,960,849,'4dotsIA · Deskathon 2026',39,'#bccde2',1500,'mm',True)
 layer.save(work/'demo.png')
 return Image.alpha_composite(Image.open(src/'marca.png').convert('RGBA'),layer).convert('RGB')

def preview():
 sheet=Image.new('RGB',(1440,1620))
 for i,k,frame in app_frames([0,4,5,10,11,12,15]):
  if k==47:sheet.paste(frame.resize((720,405)),((0 if i in [0,5,11,15] else 720),[0,4,5,10,11,12,15].index(i)//2*405))
 sheet.paste(card().resize((720,405)),(720,1215))
 sheet.save(work/'preview.jpg',quality=94)
if __name__=='__main__' and '--preview' in sys.argv:preview()


opts=['-an','-r','30','-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast','-crf','15',
      '-colorspace','bt709','-color_primaries','bt709','-color_trc','iec61966-2-1','-video_track_timescale','30000']

def render_app():
 n=0
 with sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','30',
                '-i','-','-vf','scale=out_color_matrix=bt709',*opts,work/'app.mp4'],stdin=sp.PIPE) as enc:
  for i,k,frame in app_frames(range(16)):
   if not k:print(at[i],cell.shots[i][1],flush=True)
   enc.stdin.write(frame.tobytes())
   n+=1
 assert enc.returncode==0 and n==round((at[-1]-at[0])*30)

def other_scenes():
 run('-i',src/'corte_v2f1.mp4','-i',src/'corte_v2f0.mp4','-i',src/'corte_v2f2.mp4',
     '-filter_complex','[0:v]trim=end_frame=93[a];[1:v]trim=end_frame=90[b];[a][b]xfade=duration=0.2:offset=2.9[c];[c][2:v]xfade=duration=0.2:offset=5.7',
     '-frames:v',270,*opts,work/'apoyo.mp4')
 card()
 inputs=[]
 for p in [src/'fondo.png',src/'marca.png',work/'demo.png']:
  inputs.extend(['-loop',1,'-framerate',30,'-i',p])
 run(*inputs,'-filter_complex',
     '[1:v]format=rgba,fade=in:d=0.5:alpha=1[l];[2:v]format=rgba,fade=in:st=0.28:d=0.4:alpha=1[d];'
     "[0:v][l]overlay=0:'44*pow(1-clip(t/0.65,0,1),3)':format=rgb[b];"
     '[b][d]overlay=0:0:format=rgb,scale=out_color_matrix=bt709,format=yuv420p',
     '-frames:v',150,*opts,work/'tarjeta.mp4')

def mix():
 # No mover ni estirar las voces. Los recortes deben contener solo ceros.
 pcm=np.fromfile(src/'narracion.pcm',dtype='<i2')
 assert len(pcm)==round(81.7*48000)
 for a,b,g1,g2 in [(7.17,7.91,1,0),(7.91,8,0,0),(71.3,71.74,0,1),(76.2,76.7,1,0)]:
  region=pcm[round(a*48000):round(b*48000)]
  region[:]=np.rint(region*np.linspace(g1,g2,len(region)))
 for t in reversed(cuts):
  a,b=round((t-.2)*48000),round((t+.2)*48000)
  assert not pcm[a:b].any()
  pcm=np.concatenate((pcm[:a],pcm[b:]))
 assert len(pcm)==round(duration*48000)
 pcm.tofile(work/'voz.pcm')

def probe(file):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',file]))

def export():
 parts=[src/'abre.mp4',work/'apoyo.mp4',work/'app.mp4',src/'calle.mp4',src/'carga.mp4',src/'habla.mp4',work/'tarjeta.mp4']
 for p,seconds in zip(parts,[8,9,42.9,2.2,3.8,6,5]):
  v=probe(p)['streams'][0]
  assert int(v['nb_frames'])==round(seconds*30) and v['time_base']=='1/30000',p
 (work/'lista.txt').write_text(''.join("file '"+p.resolve().as_posix()+"'\n" for p in parts),'utf8')
 tmp=work/'candidato.mp4'
 run('-f','concat','-safe',0,'-i',work/'lista.txt','-f','s16le','-ar',48000,'-ac',1,'-i',work/'voz.pcm',
     '-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-ac',2,'-ar',48000,'-b:a','192k',
     '-metadata','title=Cotiza Carga | 4dotsIA','-movflags','+faststart',tmp)
 meta=probe(tmp)
 v,a=meta['streams']
 assert (v['width'],v['height'],v['avg_frame_rate'],v['r_frame_rate'],int(v['nb_frames']))==(1920,1080,'30/1','30/1',round(duration*30))
 assert a['codec_name']=='aac' and a['sample_rate']=='48000'
 assert abs(float(meta['format']['duration'])-duration)<.01
 run('-xerror','-i',tmp,'-f','null','-')
 tmp.replace(dest)
 (work/'ffprobe.json').write_text(json.dumps(meta,indent=2),'utf8')
 ctl.mkdir(exist_ok=True)
 for j,t in enumerate([3,14.8,18.6,27,31,34.5,47.9,52,63.6,74.5],1):
  run('-ss',t,'-i',dest,'-frames:v',1,'-q:v',2,ctl/f'{j:02}_{t}s.jpg')
 print(dest,duration,flush=True)

if __name__=='__main__' and '--preview' not in sys.argv:
 mix()
 other_scenes()
 if '--reuse-app' not in sys.argv:render_app()
 export()
