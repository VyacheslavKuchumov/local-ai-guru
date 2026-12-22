#!/usr/bin/env python3
"""Start a local, opt-in llama.cpp server for inline code completion."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / 'scripts/download/manifest.json'
HOST = '127.0.0.1'
PORT = 8080
ALIAS = 'qwen2.5-coder-1.5b-base'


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
    parser.add_argument('--model', required=True, type=Path, help='local Qwen2.5-Coder-1.5B Base FIM GGUF')
    parser.add_argument('--runtime-dir', type=Path, help='local CPU or CUDA llama.cpp runtime directory')
    parser.add_argument('--preset', choices=('cpu', 'gpu'), default='cpu', help='runtime preset (default: cpu)')
    parser.add_argument('--dry-run', action='store_true', help='validate files and show argv without launch')
    options = parser.parse_args(argv)
    try:
        model = options.model.expanduser().resolve(strict=True)
        if not model.is_file() or model.suffix.lower() != '.gguf':
            raise ValueError('expected a local .gguf file')
        with model.open('rb') as stream:
            if stream.read(4) != b'GGUF':
                raise ValueError('model does not have a GGUF header')
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        runtime = Path.home() / 'local-ai-guru-data'
        runtime /= ('runtime/b11968-cpu' if options.preset == 'cpu'
                    else manifest['bundles']['runtime']['destination'])
        binary, libraries = runtime_files(options.runtime_dir.expanduser() if options.runtime_dir else runtime)
        args = [str(binary), '--model', str(model), '--alias', ALIAS, '--host', HOST,
                '--port', str(PORT), '--offline', '--parallel', '1',
                '--ctx-size', '4096', '--n-gpu-layers', '0' if options.preset == 'cpu' else '99', '--no-webui']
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
