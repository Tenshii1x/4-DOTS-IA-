from render import *
import os
os.environ['OMP_NUM_THREADS']='4'
work=tmp/'final'
work.mkdir(exist_ok=True)
def stabilize(idx,d,key):
 tr=work/(key+'.trf')
 if not tr.exists():run('-i',clips[idx],'-an','-vf',f'vidstabdetect=shakiness=6:accuracy=14:result={tr.as_posix()}','-f','null','-')
 vf=f'vidstabtransform=input={tr.as_posix()}:smoothing=18:zoom=1.5:optzoom=1:interpol=bicubic,scale=out_color_matrix=bt709:in_color_matrix=bt601,setsar=1,fps=30,tpad=stop_mode=clone:stop_duration=1'
 encode('final/'+key,d,'-i',clips[idx],'-vf',vf,'-colorspace','bt709')
if __name__=='__main__':
 for idx,d,key in [(7,8,'abre'),(8,6,'habla'),(6,3,'sonrie')]:
  stabilize(idx,d,key)
