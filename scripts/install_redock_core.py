#!/usr/bin/env python3
"""Install the optional Mac phone viewer for an existing local Codex setup."""
import argparse
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile


def write(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.chmod(f.name, mode)
    os.replace(f.name, path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--codex-home', type=Path, default=Path(os.getenv('CODEX_HOME') or '~/.codex'))
    p.add_argument('--apply', action='store_true')
    p.add_argument('--session', default='redock-core', help='Dedicated Redock tmux session')
    args = p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', args.session):
        p.error('Use a short alphanumeric tmux session name with optional - or _')
    if sys.platform != 'darwin' or sys.version_info < (3, 11):
        p.error('Requires macOS with Python 3.11+')
    import websockets.asyncio.client
    home = Path.home()
    base = home/'.local'
    src = Path(__file__).resolve().parent
    root, state = base/'lib/redock-core', base/'state/redock-core'
    launcher = base/'bin/rd-core'
    label = 'local.redock.core-windows'
    service = f'gui/{os.getuid()}'
    plist = home/'Library/LaunchAgents'/(label + '.plist')
    chome = args.codex_home.expanduser().resolve()
    path = f'{base}/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
    tm = shutil.which('tmux', path=path)
    if not tm or not chome.is_dir() or not all(os.access(base/'bin'/x, os.X_OK) for x in ['hc','redock-hook']):
        p.error('Check the Codex profile, tmux, ~/.local/bin/hc and ~/.local/bin/redock-hook')
    env = dict(HOME=str(home), PATH=path, CODEX_HOME=str(chome), LANG='en_US.UTF-8',
               TERM='xterm-256color', PYTHONNOUSERSITE='1', RD_CORE_SESSION=args.session)
    if any(f.exists() or f.is_symlink() for f in (launcher, plist, root, state)):
        p.error('An installation or conflicting path exists. Review it before changing anything.')
    if subprocess.run([tm, 'has-session', '-t', '=' + args.session], env=env, capture_output=True).returncode == 0:
        p.error('That tmux session exists. Choose a new name.')
    subprocess.run([sys.executable, '-B', src/'redock_core.py', 'preview'], env=env, check=True)
    if not args.apply:
        print('Preview only. No installation, terminal or hook registration created.')
        return
    os.umask(0o077)
    for directory in (root, state, plist.parent):
        directory.mkdir(mode=0o700, exist_ok=True, parents=True)
    script = root/'redock_core.py'
    for name in ('redock_core.py','redock_reconcile.py'):
        write(root/name, (src/name).read_bytes(), 0o600)
    wrapper = '#!/bin/sh\nexport RD_CORE_SESSION=' + shlex.quote(args.session) + '\nexport PATH=' + shlex.quote(path) + '\nexec ' + shlex.join(
        [sys.executable, '-B', str(script), 'open']) + '\n'
    write(launcher, wrapper.encode(), 0o700)
    params = dict(Label=label, EnvironmentVariables=env, RunAtLoad=True, KeepAlive=True,
                  ProgramArguments=[sys.executable, '-B', str(script), 'watch'],
                  StandardErrorPath=str(state/'watch.log'), ThrottleInterval=10)
    write(plist, plistlib.dumps(params), 0o600)
    subprocess.run(['/bin/launchctl', 'bootstrap', service, plist], check=True)
    print('Installed', args.session, 'Inspect the managed panes with the status command.')


if __name__ == '__main__':
    main()
