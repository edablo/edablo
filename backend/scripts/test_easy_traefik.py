#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2666: the Traefik of the installation test is a fixed release, and says why it fails.

e2e_easy_install.py runs on GitHub only, so its functions are taken out of the source
and run here with a stand-in `docker` and `sudo`: a Traefik that is restarting must end
in one sentence with its state, its log and the holder of the ports printed above it.
"""
import ast
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'e2e_easy_install.py')
DOCKER = '''#!/bin/sh
case "$1" in
  inspect) echo "restarting exit=1 restarts=7" ;;
  logs) echo "listen tcp :80: bind: address already in use"; echo "on-stderr-line" >&2 ;;
  ps) echo "traefik-traefik-1 Restarting" ;;
esac
'''


def main():
    bad = []

    def need(cond, what, out=''):
        if not cond:
            bad.append('%s\n%s' % (what, out))

    with open(SOURCE, encoding='utf-8') as fh:
        tree = ast.parse(fh.read())
    keep = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in ('sh', 'traefik_report', 'traefik_started'))
            or (isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') in ('TRAEFIK_IMAGE', 'TRAEFIK_YML', 'NO_CA'))]
    ip = '93.184.216.5'
    ns = {'subprocess': subprocess, 'time': time, 'ENV': None, 'app_answers': lambda: False, 'IP': ip}
    exec(compile(ast.Module(body=keep, type_ignores=[]), SOURCE, 'exec'), ns)

    need(re.fullmatch(r'traefik:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}', ns['TRAEFIK_IMAGE']),
         'the image is an exact release with its digest', ns['TRAEFIK_IMAGE'])
    need('image: %s\n' % ns['TRAEFIK_IMAGE'] in ns['TRAEFIK_YML'], 'the compose file uses it', ns['TRAEFIK_YML'])
    need('volumes: {traefik-letsencrypt: {}}' in ns['TRAEFIK_YML'], 'the volume line is intact', ns['TRAEFIK_YML'])
    # T2666: one address, so that somebody else's 443 on the machine does not stop it.
    for point, port in (('web', 80), ('websecure', 443)):
        need('--entrypoints.%s.address=%s:%d\n' % (point, ip, port) in ns['TRAEFIK_YML'],
             'the entrypoint %s names one address' % point, ns['TRAEFIK_YML'])
    # T2668: certificates are asked for at a closed port on the machine, never at Let's Encrypt.
    need(ns['NO_CA'].startswith('https://127.0.0.1:') and 'acme.caserver=%s\n' % ns['NO_CA'] in ns['TRAEFIK_YML'],
         'no certificate authority outside is asked', ns['TRAEFIK_YML'])

    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (('docker', DOCKER), ('sudo', '#!/bin/sh\necho "LISTEN 0.0.0.0:80 users:((nginx))"\n')):
            path = os.path.join(tmp, name)
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(text)
            os.chmod(path, 0o755)
        ns['ENV'] = dict(os.environ, PATH=tmp + os.pathsep + os.environ.get('PATH', ''))
        out, said = io.StringIO(), ''
        # `sh` looks the programs up on the PATH of this process.
        old = os.environ.get('PATH', '')
        os.environ['PATH'] = ns['ENV']['PATH']
        try:
            with contextlib.redirect_stdout(out):
                ns['traefik_started'](seconds=0)
        except SystemExit as e:
            said = str(e)
        finally:
            os.environ['PATH'] = old

    printed = out.getvalue()
    need('did not answer' in said, 'the test stops with a sentence', said)
    for piece in ('restarting exit=1', 'address already in use', 'on-stderr-line', 'users:((nginx))'):
        need(piece in printed, 'the report prints %r' % piece, printed)

    for line in bad:
        print('FAIL ' + line)
    print('FAILED' if bad else 'OK -- a fixed Traefik release, and its log when it does not start')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
