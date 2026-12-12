from guia_v2 import *
import guia_v2 as g,base64,re
md=Path('voz/FRASES_ELEVENLABS_FINAL.md').read_text('utf-8-sig')
rows=[[v.strip() for v in line.strip('|').split('|')] for line in md.splitlines() if line.startswith('| ') and line[2].isdigit()]
assert len(rows)==17
html=(out/'lucia.html').read_text('utf8').replace('FLOW V2','FLOW FINAL').replace('elevenlabs/','elevenlabs_final/').replace('v2.py','final.py').replace('FRASES_ELEVENLABS.md','FRASES_ELEVENLABS_FINAL.md')
html=re.sub('data:text/plain;base64,[^"]+', 'data:text/plain;base64,'+base64.b64encode(md.encode()).decode(),html)
html=html[:html.index('<article>')]+''.join(f'<article><button>Copiar</button><strong>{f} · {d} · {s}</strong><p>{t}</p></article>' for n,f,d,s,t in rows)+html[html.index('<script>'):]
(out/'lucia-final.html').write_text(html,'utf8')
g.guide=Path('voz/guia_final')
g.script=[(f,0,t) for n,f,d,s,t in rows]
asyncio.run(g.make())
