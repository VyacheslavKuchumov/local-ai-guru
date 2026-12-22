#!/usr/bin/env python3
"""Start a local, opt-in llama.cpp server for inline code completion."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / 'scripts/download/manifest.json'
HOST = '127.0.0.1'
PORT = 17808
PROFILES = {
    'qwen': ('qwen2.5-coder-base', '4096'),
    'sweep': ('sweep-next-edit-1.5b', '8192'),
    'zeta21': ('zeta2.1', '8192'),
}


def runtime_root(data_root, manifest, preset):
    bundle = 'runtime-cpu' if preset == 'cpu' else 'runtime'
    return data_root / manifest['bundles'][bundle]['destination']


def runtime_files(root):
    root = root.resolve(strict=True)
    servers, libs = [], set()
    for count, (directory, dirs, names) in enumerate(os.walk(root), 1):
        if count > 128:
            raise ValueError('runtime tree exceeds search limit')
        directory = Path(directory)
        dirs[:] = [d for d in dirs if not (directory / d).is_symlink()
                   and len(directory.relative_to(root).parts) < 5]
        for name in names:
            path = directory / name
            if (name == 'llama-server' or name.startswith('lib') and '.so' in name
                    ) and path.is_file() and path.resolve().is_relative_to(root):
                if name == 'llama-server' and os.access(path, os.X_OK):
                    servers.append(path.resolve())
                elif name != 'llama-server':
                    libs.add(str(directory))
    if len(servers) != 1:
        raise ValueError(f'expected one executable llama-server under {root}; found {len(servers)}')
    return servers[0], sorted(libs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, help='local GGUF matching the selected model profile')
    parser.add_argument('--runtime-dir', type=Path, help='local CPU or CUDA llama.cpp runtime directory')
    parser.add_argument('--preset', choices=('cpu', 'gpu'), default='cpu', help='runtime preset (default: cpu)')
    parser.add_argument('--profile', choices=PROFILES, help='model / editor prompt profile (implicit qwen requires --model)')
    parser.add_argument('--list-profiles', action='store_true', help='show profiles and API model IDs without starting')
    parser.add_argument('--port', type=int, default=PORT, help=f'loopback port (default: {PORT})')
    parser.add_argument('--dry-run', action='store_true', help='validate files and show argv without launch')
    options = parser.parse_args(argv)
    if options.list_profiles:
        for profile, (alias, _) in PROFILES.items():
            print(f'{profile}: {alias}')
        return 0
    if not 1 <= options.port <= 65535:
        parser.error('--port must be between 1 and 65535')
    if options.model is None and options.profile not in {'sweep', 'qwen'}:
        parser.error('--model is required to launch or dry-run')
    try:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        data_root = Path.home() / 'local-ai-guru-data'
        model_path = options.model
        if model_path is None:
            profile = options.profile
            bundle_id = 'qwen-coder-fim' if profile == 'qwen' else 'sweep'
            bundle = manifest['bundles'][bundle_id]
            asset = bundle['assets'][0]
            model_path = data_root / bundle['destination'] / asset['local_name']
            if (not model_path.is_file() or model_path.is_symlink()
                    or model_path.stat().st_size != asset['bytes']):
                raise ValueError(f'managed {profile} file missing or incomplete; rerun '
                                 f'scripts/download/autocomplete.py --profile {profile}')
            if profile == 'qwen':
                digest = hashlib.sha256()
                with model_path.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                if digest.hexdigest() != asset['sha256']:
                    raise ValueError('managed Qwen file SHA-256 does not match the manifest')
        model = model_path.expanduser().resolve(strict=True)
        if not model.is_file() or model.suffix.lower() != '.gguf':
            raise ValueError('expected a local .gguf file')
        with model.open('rb') as stream:
            if stream.read(4) != b'GGUF':
                raise ValueError('model does not have a GGUF header')
        runtime = runtime_root(data_root, manifest, options.preset)
        binary, libraries = runtime_files(options.runtime_dir.expanduser() if options.runtime_dir else runtime)
        alias, context = PROFILES[options.profile or 'qwen']
        args = [str(binary), '--model', str(model), '--alias', alias, '--host', HOST,
                '--port', str(options.port), '--offline', '--parallel', '1',
                '--ctx-size', context, '--n-gpu-layers', '0' if options.preset == 'cpu' else '99', '--no-webui']
        if options.dry_run:
            print(json.dumps(args, ensure_ascii=False))
            return 0
        env = {k: v for k, v in os.environ.items() if not k.startswith('LLAMA_')}
        env.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                   LD_LIBRARY_PATH=os.pathsep.join(libraries))
        os.execve(binary, args, env)
    except (OSError, ValueError) as error:
        print(f'autocomplete: {error}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
