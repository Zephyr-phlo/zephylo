from pathlib import Path
import json
from zephylo.spatial.repair_loop import RepairController,AtomicEdit
r=RepairController('poster/poster.html','poster')
steps=[]
for old,new,desc in [
('p{font-size:20px;line-height:1.39}','p{font-size:18px;line-height:1.32}','Reduce poster prose size while retaining legibility and full evidence'),
('gap:23px;padding:0 26px','gap:18px;padding:0 26px','Tighten inter-section spacing'),
('height:255px','height:210px','Rebalance method figure height; preserve entire figure'),
('height:270px','height:220px','Rebalance sensitivity figure height; preserve entire figure')]:
 step=r.step(AtomicEdit(old=old,new=new,description=desc));steps.append(step.model_dump());print(desc,step.after,r.report.measurements)
Path('verification/poster_repairs.json').write_text(json.dumps(steps,indent=2))
