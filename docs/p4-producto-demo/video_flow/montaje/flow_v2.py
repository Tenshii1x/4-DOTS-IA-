from render import *
os.environ['OMP_NUM_THREADS']='4'
def reference():
 fx=''
 for j,(a,b) in enumerate([(.42,7.42),(1.09,5.75)]):
  fx+=f'[{j}:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,aformat=channel_layouts=mono,highpass=f=78,afftdn=nr=9:nf=-40,loudnorm=I=-18:LRA=8:TP=-3,aresample=48000,afade=in:d=0.05,afade=out:st={b-a-.08}:d=0.08[a{j}];'
 run('-i',clips[7],'-i',clips[8],'-filter_complex',fx+'[a0][a1]concat=n=2:v=0:a=1','-ar',48000,'-ac',1,'-c:a','pcm_s16le','voz_lucia_referencia.wav')
def scenes():
 for i,(idx,d) in enumerate([(4,4),(3,4),(5,6),(1,4),(2,4),(0,4),(6,4)]):
  tr=f'cache/motion{i}.trf'
  run('-i',clips[idx],'-an','-vf',f'vidstabdetect=shakiness=6:accuracy=14:result={tr}','-f','null','-')
  vf=f'vidstabtransform=input={tr}:smoothing=18:zoom=1.5:optzoom=1:interpol=bicubic,scale=out_color_matrix=bt709:in_color_matrix=bt601,setsar=1,fps=30,tpad=stop_mode=clone:stop_duration=1'
  if i==6:vf+=',fade=out:st=3.6:d=0.4:color=0x14223b'
  encode('v2f'+str(i),d,'-i',clips[idx],'-vf',vf,'-colorspace','bt709')
if __name__=='__main__':
 reference()
 scenes()
