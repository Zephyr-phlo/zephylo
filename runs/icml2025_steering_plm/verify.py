from pathlib import Path
import subprocess,json
R=Path(__file__).parent
cli=str(R.parent.parent/'.venv/bin/zephylo')
for f in sorted((R/'slides').glob('slide_*.html')):
 r=subprocess.run([cli,'spatial','--mode','slide',str(f)],capture_output=True,text=True)
 (R/'verification'/f'{f.stem}_initial.json').write_text(r.stdout)
 j=json.loads(r.stdout);print(f.name,j['blockers'],[(v['kind'],v['selector'],v['message']) for v in j['violations']][:10],flush=True)
