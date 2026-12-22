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


def backend_files(root, libraries, preset):
    """Include dlopen backends not visible in the server's own DT_NEEDED."""
    root = root.resolve(strict=True)
    required = {'cpu', 'cuda'} if preset == 'gpu' else {'cpu'}
    names = re.compile(r'libggml-(cpu|cuda)(?:-[A-Za-z0-9_.-]+)?\.so(?:\.\d+)*')
    families, backends = set(), set()
    seen = 0
    for directory in libraries:
        for path in Path(directory).iterdir():
            match = names.fullmatch(path.name)
            if match is None or match[1] not in required:
                continue
            seen += 1
            if seen > 128:
                raise ValueError('too many bundled backend entries')
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(root) or not resolved.is_file():
                raise ValueError(f'backend is not a regular file inside the runtime: {path.name}')
            families.add(match[1])
            if resolved in backends:
                continue
            with resolved.open('rb') as binary:
                if binary.read(4) != b'\x7fELF':
                    raise ValueError(f'backend is not an ELF library: {path.name}')
            backends.add(resolved)
            if len(backends) > 64:
                raise ValueError('too many bundled backend libraries')
    if required - families:
        missing = ', '.join(sorted(required - families))
        raise ValueError(f'expected bundled {missing} backend is missing; rerun the download command')
    return sorted(backends)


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
        targets = [binary, *backend_files(root, libraries, args.preset)]
        failed = False
        missing_openmp = False
        for target in targets:
            result = inspect_dependencies(loader, target, libraries)
            output = '\n'.join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode or '=> not found' in output:
                failed = True
                missing_openmp |= bool(OPENMP.search(output))
                print(f'{target.name}: {output or "dependency check failed"}', file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'Dependencies not verified: {error}', file=sys.stderr)
        return 2
    if failed:
        if missing_openmp and ubuntu():
            print('Install the missing OpenMP runtime in Ubuntu/WSL:', file=sys.stderr)
            print('  sudo apt update && sudo apt install -y libgomp1', file=sys.stderr)
        return 1
    print(f'Shared libraries resolve for llama-server and {len(targets) - 1} bundled backends. '
          'No model or server was started.')
    if args.preset == 'gpu':
        print('CUDA driver and GPU availability are separate; check nvidia-smi before launch.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
