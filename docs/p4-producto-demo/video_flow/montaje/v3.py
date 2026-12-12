from guia_v3 import *
import tarjetas_v2 as cards
import mezcla_v2 as audio
import render
from v2 import validate,json
work=tmp/'v3'
work.mkdir(exist_ok=True)
source=Path('../../grabacion/app_real/out_render')
old=cards.plan.copy()
old[2]=('pregunta',(25,437,365,682),0,['¿Qué hay','dentro?'])
story=[
 (0,4,'evidencia',(25,209,365,535),56,['Una foto','de mi sala']),
 (0,1,'analizando',(25,391,365,640),0,['Analizar','imágenes']),
 (1,6,'deteccion',(25,335,365,636),0,['Muebles','y cinco','cajas']),
 (2,6,'pregunta',(25,365,365,630),0,['¿Qué hay','dentro?']),
 (3,6,'respuesta',(24,335,366,655),0,['Describo','las cajas']),
 (4,2,'respuesta-mesa',(24,431,366,655),0,['Mesa para','cuatro']),
 (4,3,'lista',(25,70,365,361),0,['Confirmo','la lista']),
 (5,6,'total',(24,304,366,374),0,['Volumen','y peso']),
 (6,5,'total',(24,375,366,508),0,['Camioneta','y dos','ayudantes']),
 (7,5,'total',(195,448,366,508),0,['Precio','estimado']),
 (8,1.2,'total',(24,623,366,677),0,['Guardo','el PDF']),
 (8,1.8,'documento',(14,384,542,540),0,['Guardo','el PDF']),
 (9,3,'total',(24,508,366,566),0,['Código','de caso'])]
def generate_card(idx,d,name,rect,scroll,lines,number,folder,prefix):
 cards.plan[idx]=(name,rect,scroll,lines)
 if name=='documento':
  cards.plan[idx]=('total',(24,0,366,101),0,lines)
 x,y,w,h,total=cards.make_card(idx,folder)
 bg=Image.open(work/f'bg{idx}.png')
 dr=ImageDraw.Draw(bg)
 dr.text((100,815),'Datos simulados',font=font(40),fill='#ccd6e7',anchor='lm')
 bg.save(work/f'bg{idx}.png')
 if name=='documento':
  Image.open(folder/'documento.png').crop(tuple(3*p for p in rect)).resize((w,h),Image.Resampling.LANCZOS).save(work/f'z{idx}.png')
 vf=f"[0:v]format=rgb24[bg];[1:v]format=rgb24,crop={w}:{h}:0:'{total-h}*(1-cos(PI*clip((t-0.65)/1.85,0,1)))/2':exact=1,fade=in:d=0.20:color=white[panel];[bg][panel]overlay=x={x}:y='{y}+18*pow(max(0,1-t/0.38),3)':format=rgb,scale=out_color_matrix=bt709,format=yuv420p"
 key=f'{prefix}{number}'
 encode(key,d,'-framerate',30,'-i',work/f'bg{idx}.png','-loop',1,'-framerate',30,'-i',work/f'z{idx}.png','-filter_complex',vf,'-colorspace','bt709')
 return work/(key+'.mp4')
def join(files,dest):
 (work/'clips.txt').write_text(''.join("file '"+os.path.relpath(f,work).replace(chr(92),'/')+"'\n" for f in files),'utf8')
 run('-f','concat','-safe',0,'-i',work/'clips.txt','-c:v','copy',dest)
def finish(deployed):
 prefix='render' if deployed else 'respaldo'
 folder=source if deployed else cards.source
 cuts=story if deployed else [(i,script[i+3][1],*c) for i,c in enumerate(old)]
 reel=Path('recorrido_v3_'+prefix+'.mp4')
 parts=[generate_card(*c,n,folder,prefix) for n,c in enumerate(cuts)]
 join(parts,reel)
 validate(reel,50)
 files=[tmp/f'v2f{i}.mp4' for i in range(7)]
 files.insert(3,reel)
 files.append(tmp/'v2end.mp4')
 pic=work/(prefix+'.mp4')
 join(files,pic)
 validate(pic,84)
 dest=work/(prefix+'_final.mp4')
 original=out/'cotiza-carga-flow_v2_mock.mp4'
 validate(original,84)
 sound=work/'mezcla.wav' if deployed else original
 run('-i',pic,'-i',sound,'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac' if deployed else 'copy','-b:a','192k','-ar',48000,'-metadata','title=Cotiza Carga | 4dotsIA | Datos simulados','-metadata','comment=Carefree - Kevin MacLeod (incompetech.com), USUAN1400037. CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ | Fragmento, fundidos y mezcla.','-movflags','+faststart',dest)
 info=validate(dest,84)
 assert info['streams'][1]['codec_name']=='aac'
 run('-xerror','-i',dest,'-f','null','-')
 label='v3' if deployed else 'respaldo'
 ctl=out/('control_'+label)
 ctl.mkdir(exist_ok=True)
 for i,t in enumerate([17.7,22,28,34,40,45,51,56,60.6,62],1):
  run('-ss',t,'-i',dest,'-frames:v',1,'-q:v',2,ctl/f'{i:02}-{t}s.jpg')
 (out/f'ffprobe_{label}.json').write_text(json.dumps(info,indent=2),'utf8')
 run('-i',dest,'-vf','fps=1,scale=320:180,tile=4x7','-q:v',2,work/(prefix+'%d.jpg'))
 dest.replace(out/('cotiza-carga-flow.mp4' if deployed else 'cotiza-carga-flow_respaldo.mp4'))
if __name__=='__main__':
 render.tmp=cards.tmp=audio.tmp=work
 audio.guide=guide3
 audio.script=script3
 audio.voice(False)
 audio.mix()
 finish(True)
 finish(False)

