from pathlib import Path
import subprocess,json,math,wave
import imageio_ffmpeg
R=Path(__file__).resolve().parents[1];V=R/'video';ff=imageio_ffmpeg.get_ffmpeg_exe()
board=json.loads((V/'storyboard.json').read_text());elapsed=0;srt=[]
def ts(s):
 ms=round(s*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);sec,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{sec:02},{ms:03}'
for i,item in enumerate(board,1):
 txt=V/f'narration_{i:02}.txt';txt.write_text(item['narration']);a=V/f'audio_{i:02}.aiff';wav=V/f'audio_{i:02}.wav'
 subprocess.run(['say','-v','Samantha','-r','182','-f',str(txt),'-o',str(a)],check=True)
 subprocess.run([ff,'-y','-i',str(a),'-ar','48000','-ac','1',str(wav)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 with wave.open(str(wav)) as w:spoken=w.getnframes()/w.getframerate()
 duration=math.ceil((spoken+.65)*30)/30
 item.update(start=elapsed,end=elapsed+duration,spoken_duration=spoken,duration=duration)
 # Sentence chunks are proportionally aligned within the measured utterance; not word-forced alignment.
 import re
 sentences=re.split(r'(?<=[.!?])\s+',item['narration']);total=sum(len(s.split()) for s in sentences);at=elapsed
 for sentence in sentences:
  end=at+spoken*len(sentence.split())/total;srt.append(f'{len(srt)+1}\n{ts(at)} --> {ts(end)}\n{sentence}\n');at=end
 clip=V/f'clip_{i:02}.mp4'
 subprocess.run([ff,'-y','-loop','1','-framerate','30','-i',str(R/f'slides/png/slide_{i:02}.png'),'-i',str(wav),'-vf','scale=1920:1080:flags=lanczos','-c:v','libx264','-preset','fast','-tune','stillimage','-crf','18','-pix_fmt','yuv420p','-r','30','-c:a','aac','-b:a','160k','-af','apad','-t',str(duration),str(clip)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 elapsed+=duration;print(f'Encoded {i}/12: {duration:.2f}s',flush=True)
(V/'storyboard.json').write_text(json.dumps(board,indent=2));(V/'presentation.srt').write_text('\n'.join(srt));(V/'concat.txt').write_text(''.join(f"file 'clip_{i:02}.mp4'\n" for i in range(1,13)))
subprocess.run([ff,'-y','-f','concat','-safe','0','-i',str(V/'concat.txt'),'-c','copy','-movflags','+faststart',str(V/'presentation.mp4')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
(V/'encoding.json').write_text(json.dumps(dict(width=1920,height=1080,fps=30,duration=elapsed,voice='Samantha',rate=182,subtitle_alignment='sentence-proportional within measured per-slide speech; not forced alignment',ffmpeg=ff),indent=2))
