from guia_v2 import *
import array
def voice(use_real):
 folder=real if use_real else guide
 missing=[f for f,_,_ in script if not (folder/f).is_file() or not (folder/f).stat().st_size]
 if missing:raise SystemExit(f'Faltan pistas en {folder}: '+', '.join(missing))
 with (tmp/'voz2.pcm').open('wb') as track:
  for f,d,_ in script:
   raw=sp.check_output(['ffmpeg','-v','error','-i',folder/f,'-ar','48000','-ac','1','-f','s16le','-'])
   blocks=[raw[i:i+960] for i in range(0,len(raw),960)]
   active=[i for i,b in enumerate(blocks) if max(map(abs,array.array('h',b)))>180]
   if not active:raise ValueError('Silencio en '+f)
   raw=b''.join(blocks[max(0,active[0]-6):active[-1]+12])
   length=len(raw)/96000
   tempo=max(1 if use_real else .96,length/(d-.32))
   if tempo>1.18:raise ValueError(f'{f} dura {length:.2f} s. Generar de nuevo para {d} s.')
   delay=min(.48,(d-length/tempo)*.44)
   print(f,round(length,2),round(tempo,3),round(delay,2),flush=True)
   (tmp/'frase.pcm').write_bytes(raw)
   eq='' if use_real else 'equalizer=f=250:t=q:w=0.8:g=1.7,equalizer=f=6000:t=q:w=1.2:g=-2.1,'
   fx=f'highpass=f=76,{eq}atempo={tempo},loudnorm=I=-18.5:LRA=8:TP=-3.5,aresample=48000,adelay={round(delay*1000)},apad,atrim=duration={d},afade=in:d=0.03,afade=out:st={d-.065}:d=0.065'
   run('-f','s16le','-ar',48000,'-ac',1,'-i',tmp/'frase.pcm','-af',fx,'-f','s16le',tmp/'v2piece.pcm')
   track.write((tmp/'v2piece.pcm').read_bytes()[:d*96000].ljust(d*96000,b'\0'))
  track.write(bytes(4*96000))
def mix():
 # 28 compases de 4/4 a 96 bpm, entrada en la foto, retirada en el logo
 fx="atrim=duration=70,loudnorm=I=-25.5:LRA=7:TP=-5,aresample=48000,afade=in:d=1.8,volume='1-0.24*clip((t-49)/2,0,1)+0.56*clip((t-65.6)/1.2,0,1)':eval=frame,afade=out:st=67.6:d=2.4,adelay=14000:all=1"
 run('-i','Carefree.mp3','-af',fx,'-c:a','pcm_s16le',tmp/'musica.wav')
 run('-f','s16le','-ar',48000,'-ac',1,'-i',tmp/'voz2.pcm','-i',tmp/'musica.wav','-filter_complex','[0:a]pan=stereo|c0=c0|c1=c0[v];[v][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.85:level=false:latency=true','-c:a','pcm_s16le',tmp/'mezcla.wav')
if __name__=='__main__':
 voice('--voz' in sys.argv)
 mix()
