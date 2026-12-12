from estabilizar_final import *
import json, numpy as np
src=Path('../../grabacion/app_real/out_final_1797092499681')
# seconds, screen, section, message, initial/final scroll in CSS px, start and travel time
shots=[
 (3.6,'inicio',1,'De Lima|a Miraflores',0,83,1.0,1.2),
 (1.5,'foto',1,'Una foto|de mi sala',0,0,0,1),
 (3.3,'evidencia',1,'Una foto|de mi sala',0,85,0.4,1.2),
 (1.2,'analizando',2,'La IA analiza|la foto',0,0,0,1),
 (3.5,'deteccion',2,'Muebles y|cuatro cajas',0,150,1.0,1.6),
 (4.7,'pregunta',2,'¿Qué hay en|las cajas?',0,58,1.3,1.4),
 (3.3,'respuesta',2,'Dos de ropa,|dos de libros',0,0,0,1),
 (1.2,'respuesta-sofa',2,'Un sofá de|tres plazas',0,0,0,1),
 (1.2,'respuesta-lampara',2,'Una lámpara|de pie',0,0,0,1),
 (3.4,'lista',2,'Confirmo|mi inventario',0,956,0.2,3.0),
 (3.9,'cotizacion',3,'2,5 m³|y 193 kg',0,104,0.6,1.6),
 (4.8,'cotizacion',3,'Camioneta de|10 pies y dos|ayudantes',104,170,1.2,1.6),
 (3.9,'cotizacion',3,'Entre US$70|y US$100',170,244,1.0,1.6),
 (1.2,'cotizacion',4,'Mi cotización|en PDF',244,244,0,1),
 (2.3,'documento',4,'Mi cotización|en PDF',0,0,0,1),
 (3.5,'cotizacion',4,'Mi código|CASO-000007',244,200,0.5,1.3)]
duration=sum(s[0] for s in shots)
W,H=452,978
X,Y=1198,51
def base():
 y,x=np.ogrid[:1080,:1920]
 light=np.exp(-((x-1424)**2+(y-460)**2)/490000)[:,:,None]
 bg=Image.fromarray((np.array([15,29,51])+light*np.array([21,37,49])).astype('uint8'))
 dr=ImageDraw.Draw(bg)
 for r in (514,610,706):
  dr.ellipse((1424-r,510-r,1424+r,510+r),outline=(36,60,82),width=2)
 shadow=Image.new('L',bg.size)
 ImageDraw.Draw(shadow).rounded_rectangle((X-24,Y+13,X+W+24,Y+H+32),72,fill=210)
 bg.paste((3,7,17),(0,0,*bg.size),shadow.filter(ImageFilter.GaussianBlur(42)))
 dr=ImageDraw.Draw(bg)
 for a,b,c in [(X-22,230,68),(X-22,326,68),(X+W+12,300,125)]:
  dr.rounded_rectangle((a,b,a+9,b+c),4,fill='#647486')
 for k,color in [(17,'#06101a'),(15,'#83919d'),(13,'#37404c'),(10,'#060a10')]:
  dr.rounded_rectangle((X-k,Y-k,X+W+k-1,Y+H+k-1),42+k,fill=color)
 logo(bg,'cotiza_carga_cabecera',430,357,165)
 mask=Image.new('L',(W*4,H*4))
 ImageDraw.Draw(mask).rounded_rectangle((0,0,W*4-1,H*4-1),168,fill=255)
 mask.resize((W,H),Image.Resampling.LANCZOS).save(work/'mask.png')
 return bg
def make(bg,i):
 d,name,stage,title,start,end,delay,travel=shots[i]
 b=bg.copy()
 dr=ImageDraw.Draw(b)
 left=144
 for j in range(4):
  l=left+162*j
  dr.rounded_rectangle((l,894,l+146,901),4,fill=orange if j<stage else '#43536b')
 dr.text((left,392),['TRASLADO','INVENTARIO','ESTIMACIÓN','SEGUIMIENTO'][stage-1],font=font(33),fill=orange,anchor='ls')
 lines=title.split('|')
 size=110
 while max(font(size).getlength(t) for t in lines)>875:size-=1
 for j,t in enumerate(lines):
  dr.text((left-4,514+j*(size+7)),t,font=font(size),fill='#f9fbff' if j==0 else '#ffab71',anchor='ls')
 b.save(work/f'b{i}.png')
 if name in ['foto','documento']:
  a=Image.open('../../grabacion/maqueta/datos/fotos/c3/sala-cajas-01/c3-sala-cajas-01-i2-f01.jpg' if name=='foto' else src/'documento.png')
  img=Image.new('RGB',(W,H),'#151a21' if name=='foto' else '#454952')
  a=a.resize((W,round(a.height*W/a.width)),Image.Resampling.LANCZOS)
  img.paste(a,(0,(H-a.height)//2))
 else:
  a=Image.open(src/(name+'.png')).convert('RGB')
  assert a.width==1170 and max(start,end)<=a.height/3-844
  img=a.resize((W,H+round((a.height/3-844)*W/390)),Image.Resampling.LANCZOS)
 img.save(work/f's{i}.png')
 top=round(start*W/390)
 delta=round(end*W/390)-top
 crop=f"{top}+({delta})*(1-cos(PI*clip((t-{delay})/{travel},0,1)))/2"
 vf=f"[1:v]format=rgb24,loop=loop=-1:size=1:start=0,setpts=N/(30*TB),crop={W}:{H}:0:'round({crop})':exact=1[s];[s][2:v]alphamerge[p];[0:v]format=rgb24,loop=loop=-1:size=1:start=0,setpts=N/(30*TB)[b];[b][p]overlay={X}:{Y}:format=rgb,scale=out_color_matrix=bt709,format=yuv420p"
 encode('final/t'+str(i),d,'-framerate',30,'-i',work/f'b{i}.png','-framerate',30,'-i',work/f's{i}.png','-i',work/'mask.png','-filter_complex',vf,'-colorspace','bt709')
def build():
 assert json.loads((src/'4.json').read_text('utf8'))['simulado'] is False
 quote=json.loads((src/'10.json').read_text('utf8'))
 assert quote['caso_id']=='CASO-000007' and quote['estado']=='completed'
 bg=base()
 for i in range(len(shots)):make(bg,i)
if __name__=='__main__':build()

