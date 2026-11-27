from pathlib import Path
import re,json
from zephylo.spatial.repair_loop import RepairController,AtomicEdit
r=RepairController('poster/poster.html','poster');steps=json.loads(Path('verification/poster_repairs.json').read_text())
def step(old,new,desc):
 s=r.step(AtomicEdit(old=old,new=new,description=desc));steps.append(s.model_dump());print(desc,s.after,r.report.measurements)
for model in ['ProLLaMA','ESM2','ESM3']:
 text=Path('poster/poster.html').read_text();m=re.search(r'<tr class=""><td>'+model+r' / Fine-tuning</td>.*?</tr>',text)
 step(m.group(),'',f'Prune {model} fine-tuning row from poster; retain in deck and web')
step('gap:18px;padding:0 26px','gap:18px;padding:0 26px;min-height:0','Constrain columns to assigned grid height after content pruning')
step('p{font-size:18px;line-height:1.32}','p{font-size:18px;line-height:1.27}','Tighten poster prose leading to fit complete nucleus content')
Path('verification/poster_repairs.json').write_text(json.dumps(steps,indent=2))
