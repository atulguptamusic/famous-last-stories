"""Read-only visual evidence of source framing and actual portrait crop paths."""
import io,json,math,subprocess
from pathlib import Path
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1]
shots=json.loads((root/'src/shots.json').read_text())
def frame(s,t):
    raw=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-ss',str(s['sourceIn']+t),'-i',str(root/'public'/s['file']),'-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1'],check=True,stdout=subprocess.PIPE).stdout
    return Image.open(io.BytesIO(raw)).convert('RGB')
for start,stop in [(0,6),(6,11),(11,17)]:
    sheet=Image.new('RGB',(900,(stop-start)*190),'#111');d=ImageDraw.Draw(sheet)
    for row,i in enumerate(range(start,stop)):
        s=shots[i]
        for col,progress in enumerate([0,.5,.97]):
            t=(s['frames']-1)/30*progress;im=frame(s,t);x,y,w,h=s['crop'];x=x+(s['endX']-x)*progress
            overlay=ImageDraw.Draw(im);overlay.rectangle((x,y,x+w-1,y+h-1),outline='#ff4060',width=3)
            im=im.resize((300,170),Image.Resampling.LANCZOS);sheet.paste(im,(col*300,row*190))
            d.text((col*300+3,row*190+172),f'Shot {i} source {s["sourceIn"]+t:.2f}s',fill='white')
    sheet.save(root/f'review/crop-paths-{start}.jpg',quality=95)
