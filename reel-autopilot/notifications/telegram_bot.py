#!/usr/bin/env python3
"""Two-way owner Telegram bot for Famous Last Stories (8 Nov 2026).

Answers only the owner's linked chat (notifications/telegram.json).
  /status /next /today /views /help   instant read-only answers
  /post [n]                           post ready reel n now (canonical post_when_ready; every gate applies)
  /make <topic>                       queue one owner topic request for the producer
  /new                                fresh Claude conversation
  anything else                       Claude answers READ-ONLY (Read/Grep/Glob only; cannot change anything)
"""
import glob, hashlib, json, os, re, subprocess, threading, time, traceback, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent                      # reel-autopilot
WORK = ROOT.parent
CFG = json.loads((BASE / 'telegram.json').read_text())
CHAT_ID = int(CFG['chat_id'])
TOKEN = json.loads(Path(CFG['token_file']).read_text())['token']
API = 'https://api.telegram.org/bot' + TOKEN + '/'
STATE = BASE / 'telegram-bot-state.json'
GUIDE = BASE / 'TELEGRAM_ASSISTANT.md'
IST, NY = ZoneInfo('Asia/Kolkata'), ZoneInfo('America/New_York')
ARTISTS = {'prince': 'Prince', 'beatles': 'The Beatles', 'freddie': 'Freddie Mercury', 'queen': 'Freddie Mercury'}
busy = threading.Lock()


def api(method, **params):
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(urllib.request.Request(API + method, data=data), timeout=70) as r:
        return json.loads(r.read().decode())


def send(text):
    text = (text or '').strip() or '(empty reply)'
    for i in range(0, len(text), 3900):
        try: api('sendMessage', chat_id=CHAT_ID, text=text[i:i + 3900], disable_web_page_preview='true')
        except Exception as e: print('send failed', type(e).__name__, flush=True)


def load_state():
    try: return json.loads(STATE.read_text())
    except Exception: return {'offset': 0}


def save_state(s):
    tmp = STATE.with_suffix('.tmp'); tmp.write_text(json.dumps(s, indent=1)); tmp.chmod(0o600); tmp.replace(STATE)


def read(p):
    return json.loads(Path(p).read_text())


def runs():
    out = []
    for p in sorted(glob.glob(str(ROOT / 'runs/*/run.json'))):
        try: out.append(read(p))
        except Exception: pass
    return out


def ist(iso):
    try: return datetime.fromisoformat(iso.replace('Z', '+00:00')).astimezone(IST).strftime('%-d %b %-I:%M %p')
    except Exception: return '?'


def next_slots(n=3):
    c = read(ROOT / 'config/settings.json'); now = datetime.now(NY); out = []
    for d in range(3):
        day = (now + timedelta(days=d)).date()
        for s in c['slots']:
            h, m = map(int, s.split(':'))
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=NY)
            if t > now: out.append(t)
    return out[:max(n, 1)]


def ready_runs():
    return sorted([r for r in runs() if r.get('status') == 'READY'], key=lambda r: r['id'])  # publisher order: oldest run first


def artist_of(r):
    a = r.get('artistFocus')
    return a.get('artist', 'reel') if isinstance(a, dict) else 'reel'


def cmd_status(_=''):
    rs = runs(); ready = ready_runs()
    making = [r for r in rs if r.get('status') in ('PRODUCING', 'REVIEWING', 'REPAIRING')]
    held = [r for r in rs[-12:] if r.get('status') == 'PUBLICATION_HELD']
    lines = [f'Ready to post: {len(ready)}'] + [f' - {r.get("title", "")}' for r in ready]
    lines.append('Being made: ' + (', '.join(f'{artist_of(r)} (started {ist(r["createdAt"])})' for r in making) or 'none'))
    if held: lines.append('Needs attention: ' + '; '.join(r.get('title') or r['id'] for r in held))
    lines.append('Next post slot: ' + next_slots(1)[0].astimezone(IST).strftime('%-I:%M %p IST'))
    try:
        out = subprocess.run(['systemctl', '--user', '--failed', '--no-legend', '--plain'], capture_output=True, text=True, timeout=20).stdout
        bad = [l.split()[0] for l in out.splitlines() if l.startswith('fls-autopilot')]
        lines.append('Automation: ' + ('problem with ' + ', '.join(bad) if bad else 'all running'))
    except Exception: pass
    return '\n'.join(lines)


def cmd_next(_=''):
    ready = ready_runs(); slots = next_slots(len(ready))
    if not ready: return 'Nothing is ready yet. Next slot: ' + slots[0].astimezone(IST).strftime('%-I:%M %p IST')
    return 'Coming up:\n' + '\n'.join(f'{i}. {s.astimezone(IST).strftime("%-I:%M %p IST")} - {r.get("title", "")}'
                                      for i, (r, s) in enumerate(zip(ready, slots), 1)) + '\n\nSend /post 1 to post number 1 now.'


def cmd_today(_=''):
    since = datetime.now(timezone.utc) - timedelta(hours=24); rows = []
    for r in runs():
        rc = r.get('receipt') or {}
        if str(r.get('status', '')).startswith('PUBLISHED') and rc.get('verifiedAt'):
            at = datetime.fromisoformat(rc['verifiedAt'])
            if at >= since: rows.append((at, r.get('title', ''), rc.get('facebook'), rc.get('youtube')))
    if not rows: return 'No reels posted in the last 24 hours.'
    rows.sort()
    return f'Posted in the last 24 hours ({len(rows)}):\n\n' + '\n\n'.join(
        f'{at.astimezone(IST).strftime("%-I:%M %p")} {t}\n{fb}\n{yt}' for at, t, fb, yt in rows)


def cmd_views(_=''):
    snaps = sorted(glob.glob(str(ROOT / 'analytics/runs/*/raw/facebook/snapshots.json')))
    if not snaps: return 'No view data yet.'
    data = [x for x in read(snaps[-1]) if x.get('title') and x.get('plays') is not None]
    if not data: return 'No view data yet.'
    data.sort(key=lambda x: x['publishedAt'], reverse=True)
    lines = ['Facebook plays, newest reels (checked ' + ist(data[0]['capturedAt']) + '):']
    lines += [f'{x["plays"]:,} - {x["title"][:55]} ({int(x["ageHours"])}h old)' for x in data[:8]]
    best = sorted(data, key=lambda x: x['plays'], reverse=True)[:3]
    lines.append('\nBest recent: ' + '; '.join(f'{x["title"][:40]} {x["plays"]:,}' for x in best))
    return '\n'.join(lines)


def cmd_post(arg=''):
    ready = ready_runs()
    if not ready: return 'No reel is ready to post right now.'
    n = int(arg) if arg.strip().isdigit() else 1
    if not 1 <= n <= len(ready): return f'Pick 1 to {len(ready)}. Send /next to see the list.'
    r = ready[n - 1]
    unit = 'fls-tg-post-' + r['id']
    p = subprocess.run(['systemd-run', '--user', '--unit', unit, '-p', 'MemoryMax=3000M', '--working-directory', str(ROOT),
                        '/usr/bin/python3', '-B', str(ROOT / 'scripts/post_when_ready.py'), r['id'], 'post', '3'],
                       capture_output=True, text=True, timeout=30)
    if p.returncode != 0: return 'Could not start posting (maybe it is already being posted).'
    return f'Posting now: {r.get("title", "")}\nAll checks still run, and it waits for the 105-minute gap if needed. You will get a "Reel live" message.'


def cmd_make(arg=''):
    topic = arg.strip()
    if len(topic) < 8: return 'Tell me the topic, e.g. /make Freddie Mercury at Live Aid 1985'
    artist = next((v for k, v in ARTISTS.items() if k in topic.lower()), None)
    if not artist: return 'Which artist? Include Prince, Beatles or Freddie in the topic.'
    path = ROOT / 'state/user-production-requests.json'
    now = datetime.now(timezone.utc)
    queue = read(path)
    if any(x.get('status') == 'PENDING' for x in queue['requests']):
        return 'There is already a topic waiting to be made. Try again after it starts.'
    rid = re.sub(r'[^a-z0-9]+', '-', artist.lower()).strip('-') + '-telegram-owner-' + now.strftime('%Y%m%dT%H%M%SZ')
    folder = ROOT / 'requests' / rid; folder.mkdir(mode=0o700)
    brief = folder / 'production-brief.md'
    brief.write_text(f'# Owner topic request (Telegram, {now.isoformat()})\n\nOwner asked: "{topic}"\n\n'
                     f'Make one viral, truthful {artist} reel on this topic. Use only real, attributable footage and '
                     'verified facts; if the exact story cannot be sourced truthfully, choose the closest verifiable '
                     'moment and say so. Apply the 7 Nov 2026 edit upgrade.\n')
    brief.chmod(0o600)
    queue['requests'].append({'id': rid, 'status': 'PENDING', 'artist': artist, 'briefPath': str(brief),
                              'briefSha256': hashlib.sha256(brief.read_bytes()).hexdigest(),
                              'requestedAt': now.isoformat(), 'exactUserInstruction': topic})
    queue['requests'] = queue['requests'][-64:]
    tmp = path.with_suffix('.tmp'); tmp.write_text(json.dumps(queue, indent=2) + '\n'); tmp.chmod(0o600); tmp.replace(path)
    return f'Queued: {artist} - "{topic}". It will be made after the reel currently in progress.'


HELP = ('Commands:\n/status - ready, being made, problems\n/next - upcoming posts\n/today - posts in the last 24 h\n'
        '/views - Facebook plays of recent reels\n/post 1 - post ready reel 1 now\n/make <topic> - queue a reel topic\n'
        '/new - fresh conversation\n\nOr just ask a question in normal words and Claude will look into it.')
COMMANDS = {'/status': cmd_status, '/next': cmd_next, '/today': cmd_today, '/views': cmd_views,
            '/post': cmd_post, '/make': cmd_make, '/help': lambda _='': HELP, '/start': lambda _='': 'Hi! ' + HELP}


def ask_claude(text):
    """Read-only: Claude can read and search the workspace but has no write, edit or shell tools."""
    state = load_state(); session = state.get('claudeSession')
    if session and time.time() - state.get('claudeSessionAt', 0) > 12 * 3600: session = None
    cmd = ['/usr/bin/claude', '-p', text, '--model', 'claude-opus-5-5', '--effort', 'medium', '--output-format', 'json',
           '--tools', 'Read,Grep,Glob', '--permission-mode', 'dontAsk',
           '--disallowedTools', 'Read(/' + str(WORK) + '/.secrets/**)', 'Grep(/' + str(WORK) + '/.secrets/**)', 'Glob(/' + str(WORK) + '/.secrets/**)',
           'Read(/home/codexmobile/.secure/**)', 'Read(/home/codexmobile/.claude/**)', 'Read(/home/codexmobile/.ssh/**)', '--add-dir', str(WORK),
           '--append-system-prompt', GUIDE.read_text()]
    if session: cmd += ['--resume', session]
    stop = threading.Event()
    def keep_typing():
        while not stop.wait(5):
            try: api('sendChatAction', chat_id=CHAT_ID, action='typing')
            except Exception: pass
    threading.Thread(target=keep_typing, daemon=True).start()
    try:
        p = subprocess.run(cmd, cwd=str(WORK), capture_output=True, text=True, timeout=10 * 60, stdin=subprocess.DEVNULL)
        try: out = json.loads(p.stdout)
        except ValueError: out = {}
        state = load_state()
        if out.get('session_id'): state.update(claudeSession=out['session_id'], claudeSessionAt=time.time())
        elif session: state.pop('claudeSession', None)
        save_state(state)
        return out.get('result') or 'Sorry, I could not answer that. Please try again.'
    except subprocess.TimeoutExpired:
        return 'That took too long, so I stopped. Try a simpler question.'
    finally:
        stop.set()


def handle(text):
    if text.startswith('/'):
        word, _, arg = text.partition(' '); word = word.split('@')[0].lower()
        if word == '/new':
            s = load_state(); s.pop('claudeSession', None); save_state(s); return send('Fresh conversation started.')
        if word in COMMANDS:
            try: return send(COMMANDS[word](arg))
            except Exception: traceback.print_exc(); return send('Could not do that right now.')
        return send('Unknown command. ' + HELP)
    if not busy.acquire(blocking=False):
        return send('Still working on your last question, one moment.')
    def work():
        try: send(ask_claude(text))
        except Exception: traceback.print_exc(); send('Sorry, something went wrong.')
        finally: busy.release()
    threading.Thread(target=work, daemon=True).start()


def main():
    print('bot started', flush=True)
    while True:
        state = load_state()
        try: updates = api('getUpdates', offset=state.get('offset', 0), timeout=50).get('result', [])
        except Exception as e:
            print('poll error', type(e).__name__, flush=True); time.sleep(10); continue
        for u in updates:
            state = load_state(); state['offset'] = u['update_id'] + 1; save_state(state)
            m = u.get('message') or {}
            if m.get('chat', {}).get('id') != CHAT_ID or not m.get('text'):
                continue  # owner's chat only, text only
            handle(m['text'].strip())


if __name__ == '__main__':
    main()
