import json
from pathlib import Path
import subprocess
import imageio_ffmpeg
root=Path.cwd()
result={}
for name in ('pipeline_steering_verified','pipeline_vggt_verified'):
    run=root/'runs'/name
    status=json.loads((run/'status.json').read_text())
    episodes=json.loads((run/'episode_trace.json').read_text())
    assert status['status']=='complete'
    assert len(episodes)==4
    assert all(e['spatial_blockers']==0 for e in episodes)
    # Decode the actual MP4 from start to finish, not only its file header.
    video=run/'video/presentation.mp4'
    process=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-i',str(video),'-f','null','-'],capture_output=True)
    assert process.returncode==0,process.stderr
    result[name]={'status':status['status'],'episodes':len(episodes),'modalities':list(status['outputs']),'blockers':0,'video_decode_exit_code':process.returncode,'video_bytes':video.stat().st_size}
(root/'verification/pipeline_acceptance.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
