from pathlib import Path
import whisper,torch,json
r=Path(__file__).resolve().parents[1];torch.set_num_threads(2)
m=whisper.load_model('small.en',download_root='/dev/shm/codex-whisper');j=m.transcribe(str(r/'qa/native-quote.wav'),fp16=False,language='en',word_timestamps=True,verbose=False);(r/'research/quote-verified.json').write_text(json.dumps(j));print(j['text'])
