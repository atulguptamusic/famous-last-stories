"""Use the established, non-celebrity stock narrator with provider word timing."""
import importlib.util
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fls_stock_voice', root.parent / 'remotion-prince-stevie-purple-rain-20260904/scripts/generate_narration.py')
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)
blocks = json.loads((root / 'research/prelock-map.json').read_text())['narration_blocks']

def make(item):
    index, script = item
    metadata = root / f'public/audio/narration-{index}-alignment.json'
    if metadata.exists():
        assert json.loads(metadata.read_text())['script'] == script
        return
    raw, words, provider = voice.elevenlabs(script)
    for word in words:
        word.update(timestampMs=(word['startMs'] + word['endMs']) / 2, confidence=None)
    source = root / f'public/audio/narration-{index}-raw.mp3'
    source.write_bytes(raw)
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source),'-af',
                    'highpass=f=65,acompressor=threshold=-18dB:ratio=2:attack=12:release=140,loudnorm=I=-15:TP=-1.5:LRA=6',
                    '-ar','48000','-ac','2','-c:a','pcm_s16le',str(root / f'public/audio/narration-{index}.wav')], check=True)
    metadata.write_text(json.dumps(dict(script=script, provider=provider, words=words), indent=2) + '\n')
    print(json.dumps(dict(block=index, endMs=words[-1]['endMs'], voice='Stock George, not a celebrity clone')), flush=True)

with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(make, enumerate(blocks)))
