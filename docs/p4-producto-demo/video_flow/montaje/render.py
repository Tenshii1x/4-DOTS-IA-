from PIL import Image,ImageFont,ImageDraw,ImageFilter
from pathlib import Path
import subprocess as sp, os, sys, shutil
os.chdir(Path(__file__).resolve().parent)
tmp=Path('cache')
tmp.mkdir(exist_ok=True)
out=Path('../out')
(out/'control').mkdir(exist_ok=True,parents=True)
clips=sorted(Path('../clips').glob('*.mp4'))
def run(*a):
 sp.run(['ffmpeg','-nostdin','-loglevel','error','-y','-filter_complex_threads','2',*map(str,a)],check=True)
def encode(name,d,*args):
 print(name,d,flush=True)
 run(*args,'-an','-r',30,'-frames:v',round(d*30),'-pix_fmt','yuv420p','-c:v','libx264','-threads',3,'-preset','veryfast','-crf',16,'-video_track_timescale',30000,tmp/f'{name}.mp4')
def font(size):return ImageFont.truetype('segoeuib.ttf',size)
navy='#14223b'
orange='#ff9855'
def logo(im,file,w,x,y):
 a=Image.open('marca/'+file+'.png').convert('RGBA')
 a=a.resize((w,round(w*a.height/a.width)),Image.Resampling.LANCZOS)
 im.paste(a,(x-w//2,y-a.height//2),a)
flow=[(7,8,'¿Qué camión pido?'),(3,4,'¿Dos viajes?'),(4,4,'¿Y si pago de más?'),(5,6,'Cotiza Carga'),(1,4,''),(2,4,'Plan de carga'),(0,4,'Un solo viaje'),(6,4,''),(8,6,'Toma una foto y cotiza')]
def stories():
 for j,(idx,d,title) in enumerate(flow):
  args=['-i',clips[idx]]
  vf='[0:v]fps=30,setsar=1'
  if title:
   f=font(62)
   w=int(f.getlength(title))+100
   im=Image.new('RGBA',(w,120))
   dr=ImageDraw.Draw(im)
   dr.rounded_rectangle((0,0,w-1,119),22,fill=(15,31,54,238))
   dr.rounded_rectangle((24,28,32,92),4,fill=orange)
   dr.text((55,54),title,font=f,anchor='lm',fill='white')
   im.save(tmp/'tag.png')
   args+=['-loop',1,'-framerate',30,'-i',tmp/'tag.png']
   start=2.1 if j==8 else .35
   vf+=f"[v];[1:v]format=rgba,fade=t=in:st={start}:d=0.24:alpha=1,fade=t=out:st={d-.5}:d=0.25:alpha=1[tag];[v][tag]overlay=(W-w)/2:890:shortest=1"
  if j==8:vf+=',fade=out:st=5.7:d=0.3'
  encode('f'+str(j),d,*args,'-filter_complex',vf)
 im=Image.new('RGB',(1920,1080),navy)
 logo(im,'cotiza_carga_cabecera',1030,960,425)
 logo(im,'equipo_4dotsia_logo',414,960,702)
 im.save(tmp/'end.png')
 encode('end',4,'-loop',1,'-framerate',30,'-i',tmp/'end.png','-vf','fade=in:d=0.3,fade=out:st=3.7:d=0.3')
if __name__=='__main__' and 'app' not in sys.argv:stories()
