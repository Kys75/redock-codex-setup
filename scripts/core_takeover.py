#!/usr/bin/env python3
"""macOS: keep one native hc attach display per verified Redock source address."""
import argparse
import ctypes
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import time
from typing import NamedTuple

HC = Path.home() / '.local/bin/hc'
PARENTS = ('/usr/libexec/sshd-session', '/usr/sbin/sshd',
           '/opt/homebrew/bin/mosh-server', str(Path.home() / '.local/bin/mosh-server'))


class View(NamedTuple):
    pid: int
    ppid: int
    born: float
    parent_born: float
    tty: str
    address: str
    runtime: str
    peer: str


def target(argv, env, peers):
    peer = env.get('SSH_CONNECTION', '').partition(' ')[0]
    if (len(argv) != 3 or Path(argv[0]).name != 'hc' or argv[1] != 'attach'
            or not re.fullmatch(r't[a-z0-9]+', argv[2])
            or env.get('HC_SESSION') != 'default'
            or env.get('REDOCK_TERM_PROGRAM') != 'redock'
            or not env.get('REDOCK_RUNTIME_ID') or peer not in peers):
        return None
    return argv[2], peer


def plan(views, now):
    pairs = []
    for peer in {v.peer for v in views}:
        group = sorted((v for v in views if v.peer == peer), key=lambda v: v.born)
        winner = group[-1]
        if (len(group) < 2 or now - winner.born < 3
                or winner.born == group[-2].born):
            continue
        pairs.extend((old, winner) for old in group[:-1])
    return pairs


class BSDInfo(ctypes.Structure):
    _fields_ = [('ids', ctypes.c_uint32 * 12), ('comm', ctypes.c_char * 16),
                ('name', ctypes.c_char * 32), ('info', ctypes.c_uint32 * 6),
                ('seconds', ctypes.c_uint64), ('microseconds', ctypes.c_uint64)]


def identity(pid):
    lib = ctypes.CDLL('/usr/lib/libproc.dylib')
    info = BSDInfo()
    buf = ctypes.create_string_buffer(4096)
    n = lib.proc_pidinfo(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info))
    if n != ctypes.sizeof(info) or lib.proc_pidpath(pid, buf, len(buf)) <= 0:
        raise ProcessLookupError(pid)
    return Path(os.fsdecode(buf.value)), info.seconds + info.microseconds / 1_000_000


def ps(pid, fields, *, env=False):
    result = subprocess.run(['/bin/ps', *(['eww'] if env else []), '-p', str(pid),
                             '-o', fields], capture_output=True, timeout=3)
    return os.fsdecode(result.stdout).strip() if result.returncode == 0 else ''


def inspect(pid, peers):
    parts = ps(pid, 'ppid=,tty=,tpgid=,pgid=,args=').split(None, 4)
    if len(parts) != 5 or parts[1] == '??' or parts[2] != parts[3]:
        return None
    ppid = int(parts[0])
    binary, born = identity(pid)
    parent, parent_born = identity(ppid)
    if binary != HC.resolve() or parent not in {Path(x).resolve() for x in PARENTS}:
        return None
    # Only retain the identifiers. Never print the environment or command line.
    raw = ps(pid, 'command=', env=True)
    fields = re.findall(r'(?:^| )(REDOCK_TERM_PROGRAM|REDOCK_RUNTIME_ID|HC_SESSION|SSH_CONNECTION)=([^ ]+)', raw)
    env = dict(fields)
    if len(fields) != len(env):
        return None
    match = target(shlex.split(parts[4]), env, peers)
    if match and identity(pid) == (binary, born):
        return View(pid, ppid, born, parent_born, parts[1], match[0], env['REDOCK_RUNTIME_ID'], match[1])
    return None


def scan(peers):
    result = subprocess.run(['/usr/bin/pgrep', '-U', str(os.getuid()), '-x', 'hc|herdr-core'],
                            capture_output=True, text=True, timeout=3)
    views = []
    for pid in result.stdout.split():
        try:
            v = inspect(int(pid), peers)
        except ProcessLookupError:
            continue
        if v:
            views.append(v)
    return views


def retire(old, winner, peers):
    if (old, winner) not in plan(scan(peers), time.time()):
        return False
    try:
        os.kill(old.pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    peers = [str(ipaddress.ip_address(ip)) for ip in json.loads(args.config.read_text())['phone_peers']]
    if not peers:
        parser.error('A verified phone address is required')
    views = scan(peers)
    pairs = plan(views, time.time())
    if not args.apply:
        print(json.dumps({'displays': len(views), 'would_detach': [v.pid for v, _ in pairs]}))
        return
    os.umask(0o077)
    directory = Path.home()/'.local/state/redock-core-takeover'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory/'guard.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status = directory/'status.json'
        prior = json.loads(status.read_text()) if status.is_file() else {}
        recent = [stamp for stamp in prior.get('recent', []) if time.time()-stamp < 60]
        count = prior.get('detached', 0)
        # Bound repeated reconnections if a client automatically opens old tabs.
        for old, winner in pairs:
            if len(recent) >= 6:
                break
            if retire(old, winner, peers):
                count += 1
                recent.append(time.time())
        tmp = directory/'status.tmp'
        tmp.write_text(json.dumps(dict(checked=time.time(), observed=len(views),
                                       detached=count, recent=recent)))
        tmp.replace(status)


if __name__ == '__main__':
    main()
