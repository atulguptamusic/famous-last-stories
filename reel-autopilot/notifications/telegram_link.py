#!/usr/bin/env python3
"""One-time: wait for the owner's first message to @flsupdatebot, save that chat, send a test."""
import json, sys, time, urllib.request, importlib.util
from pathlib import Path
BASE = Path(__file__).resolve().parent
TOKEN_FILE = BASE.parent.parent / '.secrets/telegram-bot.json'
token = json.loads(TOKEN_FILE.read_text())['token']
deadline = time.time() + 6 * 3600
while time.time() < deadline:
    with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/getUpdates?timeout=50', timeout=70) as r:
        updates = json.loads(r.read().decode()).get('result', [])
    chats = [u['message']['chat'] for u in updates if u.get('message', {}).get('chat', {}).get('type') == 'private']
    if chats:
        chat = chats[0]
        cfg = {'enabled': True, 'chat_id': str(chat['id']), 'token_file': str(TOKEN_FILE), 'bot': 'flsupdatebot',
               'linkedAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'ownerFirstName': chat.get('first_name')}
        path = BASE / 'telegram.json'; path.write_text(json.dumps(cfg, indent=1) + '\n'); path.chmod(0o600)
        spec = importlib.util.spec_from_file_location('fls_bridge_link', BASE / 'bridge.py')
        bridge = importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
        print(bridge.enqueue({'event_id': 'telegram-linked-' + cfg['chat_id'], 'kind': 'setup',
            'summary': 'Famous Last Stories updates are connected. You will get a message when each reel goes live, when its Story is shared, if something needs attention, and a daily summary.'}), flush=True)
        sys.exit(0)
    time.sleep(5)
print('no message received', flush=True); sys.exit(1)
