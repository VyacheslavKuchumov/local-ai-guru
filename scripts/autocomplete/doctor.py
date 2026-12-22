#!/usr/bin/env python3
"""Check local llama-server dependencies without launching the server."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

sys.dont_write_bytecode = True
from serve import MANIFEST, runtime_files, runtime_root

# Invoke the system glibc loader directly, not ldd and not the target executable.
LOADERS = (Path('/lib64/ld-linux-x86-64.so.2'),
           Path('/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2'))
OPENMP = re.compile(r'\blibgomp\.so(?:\.1)?\s*(?:=>\s*not found|: cannot open shared object file)')


def ubuntu():
    try:
        release = Path('/etc/os-release').read_text(encoding='utf-8')
    except OSError:
        return False
    return any(line in ('ID=ubuntu', 'ID="ubuntu"') for line in release.splitlines())


def inspect_dependencies(loader, binary, libraries):
    # Match the launcher's bundled library search path, without inheriting
    # LD_PRELOAD, LD_AUDIT or other dynamic loader switches.
    env = {'LC_ALL': 'C', 'LD_LIBRARY_PATH': os.pathsep.join(libraries)}
    return subprocess.run([str(loader), '--list', str(binary)], env=env,
                          capture_output=True, text=True, timeout=15, check=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preset', choices=('cpu', 'gpu'), default='cpu')
    args = parser.parse_args(argv)
    system, machine = platform.system(), platform.machine()
    print(f'{args.preset.upper()} dependencies: {system} {machine}')
    if system != 'Linux' or machine not in ('x86_64', 'amd64'):
        print('The packaged runtime requires x86-64 Linux; on Windows, run inside WSL.', file=sys.stderr)
        return 2
    try:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        root = runtime_root(Path.home() / 'local-ai-guru-data', manifest, args.preset)
        print(f'Runtime: {root}')
        if not root.is_dir():
            print('Dependencies not checked: runtime is not installed.', file=sys.stderr)
            print(f'Install the selected bundle explicitly: python3 scripts/download/autocomplete.py --preset {args.preset}',
                  file=sys.stderr)
            return 2
        binary, libraries = runtime_files(root)
        loader = next((p for p in LOADERS if p.is_file() and os.access(p, os.X_OK)), None)
        if loader is None:
            raise ValueError('system x86-64 glibc loader is missing; use the supported Ubuntu runtime')
        result = inspect_dependencies(loader, binary, libraries)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'Dependencies not verified: {error}', file=sys.stderr)
        return 2
    output = '\n'.join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    if output:
        print(output, file=sys.stderr if result.returncode else sys.stdout)
    if result.returncode or '=> not found' in output:
        if OPENMP.search(output) and ubuntu():
            print('Install the missing OpenMP runtime in Ubuntu/WSL:', file=sys.stderr)
            print('  sudo apt update && sudo apt install -y libgomp1', file=sys.stderr)
        return 1
    print('Shared libraries resolve. No model or server was started.')
    if args.preset == 'gpu':
        print('CUDA driver and GPU availability are separate; check nvidia-smi before launch.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
