from guia_v2 import *
source=Path('../../grabacion/app_real/out_flow3/control')
# Recortes en píxeles CSS de las capturas 3x. El cuarto valor permite desplazamiento vertical.
plan=[
 ('fotos',(25,412,365,737),82,['Una foto','de mi sala']),
 ('seis-cajas',(25,395,365,655),0,['El agente','reconoce','seis cajas']),
 ('pregunta',(25,373,365,680),0,['¿Qué hay','dentro?']),
 ('respuesta-contenido',(25,383,365,617),0,['Describo','las cajas']),
 ('inventario-aclarado',(25,391,365,698),0,['Confirmo','la lista']),
 ('cotizacion-final',(24,554,366,624),0,['2,53 m³','197 kilos']),
 ('cotizacion-final',(24,625,366,698),0,['Camioneta','y un','ayudante']),
 ('cotizacion-final',(195,697,366,758),0,['Precio de','ejemplo']),
 ('pdf',(24,659,366,762),0,['Guardo','el PDF']),
 ('codigo-caso',(10,260,380,323),0,['Pedido','enviado'])]
def make_card(i,folder=source):
 name,rect,scroll,lines=plan[i]
 im=Image.open(folder/(name+'.png')).convert('RGB')
 assert im.size==(1170,2532)
 a,b,c,e=rect
 z=im.crop((3*a,3*b,3*c,3*(e+scroll)))
 w=min(1050,round(899*(c-a)/(e-b)),(c-a)*5)
 w+=w%2
 h=round(w*(e-b)/(c-a));h+=h%2
 total=h+round(w*scroll/(c-a))
 z=z.resize((w,total),Image.Resampling.LANCZOS)
 bg=Image.new('RGB',(1920,1080),navy)
 logo(bg,'cotiza_carga_cabecera',365,277,148)
 dr=ImageDraw.Draw(bg)
 size=102
 while max(font(size).getlength(s) for s in lines)>602:size-=1
 for j,s in enumerate(lines):
  dr.text((94,516+(j-(len(lines)-1)/2)*size*1.18),s,font=font(size),fill=orange if j==len(lines)-1 else 'white',anchor='lm')
 for j in range(len(plan)):
  x=100+56*j
  dr.rounded_rectangle((x,925,x+42,934),5,fill=orange if j<=i else '#43526b')
 pad=24
 card=Image.new('RGBA',(w+pad*2,h+pad*2))
 ImageDraw.Draw(card).rounded_rectangle((0,0,card.width-1,card.height-1),36,fill='white')
 x,y=1286-w//2,540-h//2
 bg.paste(card,(x-pad,y-pad),card)
 bg.save(tmp/f'bg{i}.png')
 z.save(tmp/f'z{i}.png')
 forcheck=bg.copy()
 forcheck.paste(z.crop((0,0,w,h)),(x,y))
 forcheck.resize((640,360)).save(tmp/f'check{i}.png')
 return x,y,w,h,total
def cards(folder=source):
 for i,(_,d,_) in enumerate(script[3:13]):
  x,y,w,h,total=make_card(i,folder)
  # La foto se desplaza hasta el botón. Los demás recortes se asientan al entrar.
  vf=f"[0:v]format=rgb24[bg];[1:v]format=rgb24,crop={w}:{h}:0:'{total-h}*(1-cos(PI*clip((t-1.3)/1.75,0,1)))/2':exact=1,fade=in:d=0.25:color=white[panel];[bg][panel]overlay=x={x}:y='{y}+18*pow(max(0,1-t/0.38),3)':format=rgb,scale=out_color_matrix=bt709,format=yuv420p"
  encode('v2a'+str(i),d,'-framerate',30,'-i',tmp/f'bg{i}.png','-loop',1,'-framerate',30,'-i',tmp/f'z{i}.png','-filter_complex',vf,'-colorspace','bt709')
 (tmp/'cards.txt').write_text(''.join(f"file 'v2a{i}.mp4'\n" for i in range(len(plan))),'utf8')
 run('-f','concat','-safe',0,'-i',tmp/'cards.txt','-c','copy','recorrido_v2.mp4')
def closing():
 im=Image.new('RGB',(1920,1080),navy)
 logo(im,'cotiza_carga_cabecera',1030,960,396)
 logo(im,'equipo_4dotsia_logo',414,960,668)
 ImageDraw.Draw(im).text((960,950),'Música   ·   Carefree   /   Kevin MacLeod   ·   CC BY 4.0',font=ImageFont.truetype('segoeui.ttf',34),anchor='mm',fill='#c8d2e4')
 im.save(tmp/'v2end.png')
 encode('v2end',4,'-loop',1,'-framerate',30,'-i',tmp/'v2end.png','-vf','scale=out_color_matrix=bt709,fade=in:d=0.32:color=0x14223b,fade=out:st=3.65:d=0.35','-colorspace','bt709')
if __name__=='__main__':
 closing()
 cards()
