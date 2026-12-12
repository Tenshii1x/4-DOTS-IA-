from render import *
# Duración final, inicio y fin en recorrido, instante ampliado, recorte (390x844), sección, rótulo
plan=[
(5,27.91,28.63,28.2,(30,443,360,744),'FOTO','Subo una foto'),
(6,28.65,28.79,28.74,(26,390,364,535),'ANÁLISIS','La IA identifica objetos'),
(5,28.91,30.95,30,(24,395,366,565),'INVENTARIO','Sofá, lámpara y seis cajas'),
(6,31.08,31.61,31.5,(26,369,364,533),'CAJAS CERRADAS','¿Qué hay dentro?'),
(4,32,33.88,33,(25,394,365,543),'CONTENIDO','Describo las cajas'),
(3,34,38.12,36,(24,362,366,576),'INVENTARIO','Confirmo las cantidades'),
(6,38.6,40.35,40,(22,521,368,595),'VOLUMEN Y PESO','2,53 m³ · 197 kg'),
(5,40.35,41.55,40,(22,590,368,729),'CAMIONETA DE 10 PIES','Un ayudante'),
(5,41.55,42.85,42,(195,665,366,729),'TARIFAS DE EJEMPLO','US$ 250–330'),
(2,42.85,44.4,40,(22,727,368,832),'COTIZACIÓN','Descargo el PDF'),
(3,44.5,47.5,46,(10,145,380,207),'SOLICITUD ENVIADA','Recibo mi código')]
def shadow(im,box,r):
 mask=Image.new('L',im.size)
 ImageDraw.Draw(mask).rounded_rectangle(box,r,fill=46)
 im.paste(navy,(0,0,*im.size),mask.filter(ImageFilter.GaussianBlur(32)))
if '--continuo' in sys.argv:
 offset=0
 for i,(d,a,b,t,box,stage,title) in enumerate(plan):
  plan[i]=(d,offset,offset+d,offset+d*.6,box,stage,title)
  offset+=d
def build():
 for j,(d,a,b,t,box,stage,title) in enumerate(plan):
  im=Image.new('RGBA',(1920,1080),'#f3f6fa')
  shadow(im,(186,65,666,1052),60)
  dr=ImageDraw.Draw(im)
  dr.rounded_rectangle((182,40,657,1039),56,fill='#101d30',outline='#516176',width=4)
  dr.rounded_rectangle((200,64,639,1015),36,fill=(0,0,0,0))
  dr.rounded_rectangle((385,50,455,54),2,fill='#526073')
  dr.rounded_rectangle((343,1025,497,1029),2,fill='#bcc7d5')
  dr.rounded_rectangle((805,135,875,144),4,fill='#f67c28')
  dr.text((900,137),stage,font=font(32),anchor='lm',fill='#425572')
  size=86
  while font(size).getlength(title)>1010:size-=2
  dr.text((800,255),title,font=font(size),anchor='lm',fill=navy)
  run('-ss',t,'-i','recorrido.mp4','-vf','scale=780:1688','-frames:v',1,tmp/'still.png')
  zoom=Image.open(tmp/'still.png').crop(tuple(2*x for x in box))
  w=min(962,int(550*zoom.width/zoom.height))
  h=round(w*zoom.height/zoom.width)
  zoom=zoom.resize((w,h),Image.Resampling.LANCZOS)
  x,y=800,625-h//2
  bg=im.copy()
  im=Image.new("RGBA",im.size)
  shadow(im,(x,y+14,x+w+36,y+h+50),35)
  dr=ImageDraw.Draw(im)
  dr.rounded_rectangle((x,y,x+w+36,y+h+36),34,fill='white')
  mask=Image.new('L',(w,h))
  ImageDraw.Draw(mask).rounded_rectangle((0,0,w,h),18,fill=255)
  im.paste(zoom,(x+18,y+18),mask)
  im.crop((715,290,1915,956)).save(tmp/"zoom.png")
  im=bg
  dr=ImageDraw.Draw(im)
  for k in range(len(plan)):
   l=802+k*89
   dr.rounded_rectangle((l,961,l+73,968),3,fill='#ed792b' if k<=j else '#d4dee9')
  im.save(tmp/f'a{j}.png')
  vf=f"[0:v]scale=440:952,setsar=1,setpts=(PTS-STARTPTS)*{min(5,d/(b-a))},fps=30,tpad=stop_mode=clone:stop_duration={d},pad=1920:1080:200:64[screen];[screen][1:v]overlay=0:0[base];[2:v]format=rgba,fade=in:st=0:d=0.24:alpha=1[z];[base][z]overlay=715:'290+32*pow(max(0,1-t/0.38),3)'"
  encode('a'+str(j),d,'-ss',a,'-t',round(b-a,4),'-i','recorrido.mp4','-i',tmp/f'a{j}.png','-loop',1,'-framerate',30,'-i',tmp/'zoom.png','-filter_complex',vf)
if __name__=='__main__':build()
