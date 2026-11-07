from pathlib import Path
import json,subprocess,torch,whisper
r=Path(__file__).resolve().parents[1];torch.set_num_threads(2)
f=r/'qa/mix-asr.wav';subprocess.run(['ffmpeg','-v','error','-y','-i',str(r/'public/audio/final-mix.m4a'),'-ar','16000','-ac','1',str(f)],check=True)
m=whisper.load_model('base.en');d=m.transcribe(str(f),language='en',word_timestamps=True,fp16=False,condition_on_previous_text=False)
(r/'qa/mix-asr.json').write_text(json.dumps(d,indent=2));print(d['text'],flush=True)
