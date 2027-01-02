#!/usr/bin/env python3
"""Local Codex terminals in one phone-facing tmux session. No model input."""
import argparse
import collections
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

SESSION = os.environ.get('RD_CORE_SESSION', 'redock-core')
if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', SESSION):
    raise ValueError('Invalid phone session name')
ROOT = Path.home() / '.local/state/redock-core'
HOME = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex').expanduser()
HOOK = Path.home() / '.local/bin/redock-hook'
HC = Path.home() / '.local/bin/hc'
TMUX = shutil.which('tmux') or '/opt/homebrew/bin/tmux'
REG = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'redock-hook/chat/sessions.json'
MARK = 'redock-core-v1'
FAIL = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)


def codex_title_match(title):
    # Legacy titles start with the ID. Topic-first titles end with the
    # identity pair and an optional activity spinner. Never guess between IDs.
    text = re.sub(r'^\[ [!.] \] Action Required \| ', '', title or '')
    pattern = r'(?:^| \| )([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{5}(?:[a-f0-9]{7})?)(?:\.\.\.|…)? \| codex(?= |$)'
    hits = list(re.finditer(pattern, text))
    if len(hits) != 1:
        return None
    hit = hits[0]
    if hit.start() and not re.fullmatch(r'[ \u2800-\u28ff]*', text[hit.end():]):
        return None
    return hit


def prefix(t):
    fg = t.get('foreground') or {}
    if (not re.fullmatch('t[a-z0-9]+', t['address']) or t['state'] != 'live'
            or (t.get('status') or {}).get('app') != 'codex'
            or fg.get('name') != 'codex' or not fg.get('pid')
            or any(x == '--remote' or x.startswith('--remote=') for x in fg.get('argv', []))):
        return None
    m = codex_title_match(t.get('title'))
    return m[1] if m else None


def key(t):
    identity = [t['address'], t['created_ms'], t['pid'], t['foreground']['pid'], prefix(t)]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]


def caption(t):
    where = (t.get('labels') or {}).get('where') or ''
    project, _, tab = where.rpartition(' / ')
    if not tab or tab.isdecimal() or codex_title_match(tab):
        match = codex_title_match(t.get('title'))
        title = ''
        if match:
            title = match.string[:match.start()] if match.start() else match.string[match.end():]
        title = re.sub(r'^[\u2800-\u28ff |]+', '', title).split(' | ')[0]
        tab = title or 'Codex'
    # tmux expands # formats and may interpret control characters in names.
    name = ' / '.join(x for x in (project, tab) if x)
    name = ''.join(c if c.isprintable() and c != '#' else ' ' for c in name)
    return ' '.join(name.split())[:48] or 'Codex'


def has_transcript(pid, path):
    files = subprocess.check_output(['/usr/sbin/lsof', '-nP', '-Fn', '-p', str(pid)],
                                    timeout=3, stderr=subprocess.DEVNULL)
    return b'n' + os.fsencode(path.resolve()) in files.splitlines()


def bindings(items, home):
    """Use the live Codex server or a standalone Codex process's open file."""
    from redock_reconcile import live_threads, RestoreError
    sessions = home / 'sessions'
    rows, shared = {}, {}
    counts = collections.Counter(map(prefix, items))
    for t in items:
        pre = prefix(t)
        if not pre or counts[pre] != 1:
            continue
        files = list(sessions.glob('*/*/*/*' + pre + '*.jsonl'))
        if len(files) != 1:
            continue
        file = files[0]
        try:
            with file.open('rb') as f:
                meta = json.loads(f.readline(1024 * 1024))
            fg, sid = t['foreground'], meta['payload']['id']
            if (meta['type'] != 'session_meta' or str(uuid.UUID(sid)) != sid
                    or not sid.startswith(pre) or not file.name.endswith(sid + '.jsonl')
                    or Path(meta['payload']['cwd']).resolve() != Path(fg['cwd']).resolve()):
                continue
            row = dict(session_id=sid, cwd=meta['payload']['cwd'], transcript_path=str(file))
            if '--no-daemon' in fg['argv']:
                if has_transcript(fg['pid'], file):
                    rows[t['address']] = row
            else:
                shared[t['address']] = row
        except FAIL:
            continue
    if shared:
        try:
            threads = live_threads({'codex_home': str(home)}, {v['session_id'] for v in shared.values()})
        except FAIL + (RestoreError, ImportError, TimeoutError):
            return rows
        for addr, row in shared.items():
            thread = threads.get(row['session_id']) or {}
            if (thread.get('id') == row['session_id'] and not thread.get('ephemeral')
                    and (thread.get('status') or {}).get('type') in ('active', 'idle')
                    and thread.get('path') and thread.get('cwd')
                    and Path(thread['path']).resolve() == Path(row['transcript_path']).resolve()
                    and Path(thread['cwd']).resolve() == Path(row['cwd']).resolve()):
                rows[addr] = row
    return rows


def chat_environment(base, home, mux, pane):
    env = {k: v for k, v in base.items() if not k.startswith(
        ('HERDR_', 'HC_', 'TMUX', 'REDOCK_RUNTIME_', 'REDOCK_TERM_', 'REDOCK_SHELL_'))}
    env.update(CODEX_HOME=str(home), TMUX=mux, TMUX_PANE=pane)
    return env


def binding_state(rows, sid, socket, pane):
    found = False
    for row in rows:
        loc = row.get('terminal') or {}
        if (loc.get('kind') != 'tmux' or loc.get('session') != SESSION
                or loc.get('pane_id') != pane or row.get('multiplexer_socket') != socket
                or row.get('session_state') != 'active'):
            continue
        if row.get('session_id') != sid or row.get('agent') != 'codex':
            return 'conflict'
        found = True
    return 'ok' if found else 'missing'


def hc(*args):
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state')
    session = os.environ.get('HC_SESSION') or 'default'
    if not (state / 'herdr-core' / session / (session + '.sock')).is_socket():
        raise ValueError('Core is offline')
    return json.loads(subprocess.check_output([HC, *args, '--json'], timeout=5,
                                              stderr=subprocess.DEVNULL))


def current():
    # Avoid starting a stopped Core during a scheduled check.
    server = hc('server', 'status')
    if not server.get('pid'):
        raise ValueError('Core unavailable')
    items = []
    for row in hc('ls')['terminals']:
        if (row.get('agent') == 'codex' and row['state'] == 'live'
                and re.fullmatch('t[a-z0-9]+', row['address'])):
            t = hc('get', row['address'])
            if t['address'] == row['address'] and prefix(t):
                items.append(t)
    return items


def valid(addr, token):
    t = hc('get', addr)
    return t['address'] == addr and prefix(t) and key(t) == token


def registered(row, mux, pane):
    rows = json.loads(REG.read_text())['sessions'] if REG.is_file() else []
    return binding_state(rows, row['session_id'], mux.split(',')[0], pane)


def chat_event(row, mux, pane, event):
    payload = {k: row[k] for k in ('session_id', 'cwd', 'transcript_path')}
    payload.update(hook_event_name=event, source='resume')
    subprocess.run([HOOK, 'agent-event', '--agent', 'codex', '--stdin', '--chat-only'],
                   input=json.dumps(payload).encode(), env=chat_environment(os.environ, HOME, mux, pane),
                   timeout=6, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def retire_missing(rows, mux, present):
    # Only the Chat binding ends. No terminal, process or transcript is removed.
    for row in rows:
        loc = row.get('terminal') or {}
        pane = loc.get('pane_id') or ''
        if (loc.get('session') == SESSION and loc.get('kind') == 'tmux'
                and re.fullmatch(r'%\d+', pane) and pane not in present
                and row.get('agent') == 'codex' and row.get('session_state') == 'active'
                and row.get('multiplexer_socket') == mux.split(',')[0]):
            chat_event(row, mux, pane, 'SessionEnd')


def register(row, mux, pane):
    state = registered(row, mux, pane)
    if state == 'missing':
        chat_event(row, mux, pane, 'SessionStart')
        # The native writer can finish after agent-event itself returns.
        for _ in range(15):
            time.sleep(.06)
            state = registered(row, mux, pane)
            if state != 'missing':
                break
    return state


def mux(*args):
    return subprocess.check_output([TMUX, *args], text=True, timeout=5,
                                   stderr=subprocess.DEVNULL).rstrip('\n')


def windows():
    try:
        mux('has-session', '-t', '=' + SESSION)
    except subprocess.CalledProcessError:
        return {}, '', ''
    fmt = ('#{@rd_owner}|#{@rd_key}|#{pane_id}|#{window_active}|#{pane_active}|'
           '#{session_attached}|#{socket_path},#{pid},#{session_id}|#{window_name}')
    lines = mux('list-panes', '-s', '-t', '=' + SESSION, '-F', fmt)
    items, live, ident = {}, '', ''
    for line in lines.splitlines():
        owner, token, pane, active, selected, clients, server, name = line.split('|', 7)
        if owner != MARK:
            raise ValueError('unmanaged session')
        ident = server.replace('$', '')
        if token and token in items:
            raise ValueError('ambiguous phone target')
        if token:
            items[token] = (pane, name)
            if active == selected == '1' and int(clients):
                live = pane
    return items, live, ident


def create(t, first):
    name = caption(t) + ' · ' + t['address']
    opts = ('new-session', '-s', SESSION) if first else ('new-window', '-t', '=' + SESSION + ':')
    pane = mux(*opts, '-d', '-n', name, '-P', '-F', '#{pane_id}',
               sys.executable, '-B', '-S', str(Path(__file__).resolve()), 'view', t['address'], key(t))
    if first:
        mux('set-option', '-t', pane, '@rd_owner', MARK,
            ';', 'set-option', '-t', pane, 'mouse', 'on',
            ';', 'set-option', '-t', pane, 'destroy-unattached', 'off')
    mux('set-option', '-p', '-t', pane, '@rd_key', key(t),
        ';', 'set-option', '-w', '-t', pane, 'automatic-rename', 'off',
        ';', 'set-option', '-w', '-t', pane, 'allow-rename', 'off',
        ';', 'set-option', '-w', '-t', pane, 'remain-on-exit', 'off')
    return pane, name


def sync():
    items = current()
    verified = bindings(items, HOME)
    panes, _, ident = windows()
    known = {}
    for t in items:
        addr, token = t['address'], key(t)
        if token not in panes:
            panes[token] = create(t, not ident)
            if not ident:
                _, _, ident = windows()
        pane, name = panes[token]
        expected = caption(t) + ' · ' + addr
        if name != expected:
            mux('rename-window', '-t', pane, expected)
        known[token] = dict(pane=pane, address=addr, chat='unverified')
    actual, _, ident = windows()
    if ident and REG.is_file():
        present = set(mux('list-panes', '-s', '-t', '=' + SESSION, '-F', '#{pane_id}').splitlines())
        retire_missing(json.loads(REG.read_text())['sessions'], ident, present)
    for token, item in known.items():
        addr = item['address']
        if addr not in verified or actual.get(token, (None,))[0] != item['pane']:
            continue
        try:
            if valid(addr, token):
                item['chat'] = register(verified[addr], ident, item['pane'])
        except FAIL:
            item['chat'] = 'unavailable'
    return known


def publish(known):
    panes, active, ident = windows()
    ready = {k: v for k, v in known.items() if panes.get(k, (None,))[0] == v['pane']}
    state = {'active': active, 'panes': ready, 'server': ident}
    state_file = ROOT/'state.json'
    if state_file.exists() and (not active or time.time() - state_file.stat().st_mtime < 4):
        if state_file.read_text() == json.dumps(state):
            return bool(active), len(ready) != len(known)
    tmp = ROOT/'state.tmp'
    tmp.write_text(json.dumps(state))
    tmp.replace(state_file)
    return bool(active), len(ready) != len(known)


def watch():
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (ROOT/'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        due, known = 0, {}
        while True:
            try:
                if time.monotonic() >= due:
                    known = sync()
                    due = time.monotonic() + 20
                active, missing = publish(known)
                if missing:
                    due = 0
                time.sleep(.4 if active else 2)
            except FAIL as exc:
                print('Sync pending:', type(exc).__name__, file=sys.stderr, flush=True)
                due = 0
                time.sleep(5)


def visible(item, addr, pane):
    return (item.get('pane') == pane and item.get('address') == addr
            and item.get('chat') != 'conflict')


def view(addr, token):
    """Run the viewer only while this pane is visible. Never send keys to Core."""
    import termios
    import tty
    pane = os.environ['TMUX_PANE']
    original = termios.tcgetattr(0)
    child = None
    started = time.monotonic()
    next_check = 0
    state_file = ROOT/'state.json'
    try:
        tty.setraw(0)
        print('正在连接已有对话…', end='\r\n', flush=True)
        while True:
            try:
                state = json.loads(state_file.read_text())
                fresh = time.time() - state_file.stat().st_mtime < 15
            except (OSError, ValueError):
                state, fresh = {}, False
            item = state.get('panes', {}).get(token, {})
            ours = (item.get('pane') == pane and item.get('address') == addr
                    and state.get('server') == os.environ['TMUX'])
            if state and not ours and time.monotonic() - started > 15:
                return
            show = fresh and ours and state.get('active') == pane and visible(item, addr, pane)
            if show and time.monotonic() >= next_check:
                if not valid(addr, token):
                    return
                next_check = time.monotonic() + 2
            if child and child.poll() is not None:
                return
            if show and not child:
                # Do not replay input typed while waiting for the right terminal.
                termios.tcflush(0, termios.TCIFLUSH)
                termios.tcsetattr(0, termios.TCSANOW, original)
                child = subprocess.Popen([HC, 'attach', addr])
            if not show and child:
                stop_view(child)
                child = None
                next_check = 0
                tty.setraw(0)
            time.sleep(.25 if child else .4)
    finally:
        if child:
            stop_view(child)
        termios.tcsetattr(0, termios.TCSANOW, original)


def stop_view(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['preview', 'watch', 'view', 'open', 'status'])
    parser.add_argument('args', nargs='*')
    args = parser.parse_args()
    if args.command == 'preview':
        items = current()
        verified = bindings(items, HOME)
        for t in items:
            print(t['address'], caption(t), 'verified' if t['address'] in verified else 'terminal-only')
    elif args.command == 'watch':
        watch()
    elif args.command == 'view':
        view(*args.args)
    elif args.command == 'open':
        if not windows()[2]:
            raise SystemExit('No managed redock-core session.')
        os.execl(TMUX, TMUX, 'attach-session', '-t', '=' + SESSION)
    else:
        print((ROOT/'state.json').read_text())


if __name__ == '__main__':
    main()
