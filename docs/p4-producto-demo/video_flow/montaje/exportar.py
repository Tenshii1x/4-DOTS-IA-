from app import *
import array, math
def finish():
 names=['f0','f1','f2','f3']+['a'+str(i) for i in range(len(plan))]+['f'+str(i) for i in range(4,9)]+['end']
 (tmp/'lista.txt').write_text(''.join(f"file '{n}.mp4'\n" for n in names),'utf8')
 times=[0,8,12,16,22,27,33,38,44,51,57,62,67,72,76,80,84,88,94]
 with open(tmp/'audio.pcm','wb') as track:
  for i,(start,end) in enumerate(zip(times,times[1:]),1):
   d=end-start
   cam=i in (1,18)
   prefix=('alt'+str(i) if i in (5,6) and '--luz' not in sys.argv else f'{i:02}')
   files=[clips[7 if i==1 else 8]] if cam else sorted(Path('voz').glob(prefix+'-*.mp3'))
   assert files, prefix
   data=b''
   for file in files:
    raw=sp.check_output(['ffmpeg','-loglevel','error','-i',file,'-vn','-ar','48000','-ac','1','-f','s16le','-'])
    if not cam:
     chunks=[raw[j:j+960] for j in range(0,len(raw),960)]
     active=[j for j,c in enumerate(chunks) if max(map(abs,array.array('h',c)))>150]
     raw=b''.join(chunks[max(0,active[0]-7):active[-1]+12])
    if data:data+=bytes(14400)
    data+=raw
   length=len(data)/96000
   speed=1 if cam else max(.93,length/(d-.25))
   delay=0 if cam else min(.86 if i==15 else .36,(d-length/speed)*.42)
   print(i,round(length,2),round(speed,3),files,flush=True)
   (tmp/'source.pcm').write_bytes(data)
   tempo="" if cam else f"atempo={speed},"
   fx=f'highpass=f=70,{tempo}loudnorm=I=-17:TP=-2:LRA=8,aresample=48000,adelay={round(delay*1000)},apad,atrim=duration={d},afade=in:d=0.03,afade=out:st={d-.09}:d=0.09'
   run('-f','s16le','-ar',48000,'-ac',1,'-i',tmp/'source.pcm','-af',fx,'-f','s16le',tmp/'piece.pcm')
   track.write((tmp/'piece.pcm').read_bytes()[:d*96000].ljust(d*96000,b'\0'))
  track.write(bytes(4*96000))
 target=out/'cotiza-carga-flow.mp4'
 run('-f','concat','-safe',0,'-i',tmp/'lista.txt','-f','s16le','-ar',48000,'-ac',1,'-i',tmp/'audio.pcm','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',tmp/'final.mp4')
 for n,t in enumerate([3,18,35,40,54,64,71,91],1):
  run('-ss',t,'-i',tmp/'final.mp4','-frames:v',1,'-q:v',2,out/'control'/f'{n:02}-{t}s.jpg')
 sp.run(['ffprobe','-v','error','-show_entries','stream=codec_name,width,height,r_frame_rate,duration,nb_frames:format=duration,size',tmp/'final.mp4'],check=True)
 (tmp/'final.mp4').replace(target)
if '--unir' not in sys.argv:
 if '--voz' not in sys.argv:
  stories()
  build()
finish()
