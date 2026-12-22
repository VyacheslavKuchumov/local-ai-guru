#!/usr/bin/env python3
"""Explicitly prepare one local autocomplete runtime and model."""
import argparse
import json
import sys
import tarfile
import urllib.error

from download import DownloadError, manifest, run_bundle, selected_info


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preset', choices=('cpu', 'gpu'), default='cpu')
    parser.add_argument('--profile', choices=('sweep',), default='sweep',
                        help='pinned model bundle; supply other GGUFs manually to serve.py')
    parser.add_argument('--dry-run', action='store_true', help='show exact download bytes; no writes or network')
    args = parser.parse_args(argv)
    try:
        data = manifest()
        bundles = ('runtime-cpu' if args.preset == 'cpu' else 'runtime', args.profile)
        plan = [selected_info(bundle, data) for bundle in bundles]
        print(json.dumps({'bundles': plan, 'size_bytes': sum(p['size_bytes'] for p in plan)}, indent=2), flush=True)
        if args.dry_run:
            return 0

        def progress(asset, stage, done, total):
            print(f'{asset["local_name"]}: {stage} ({done}/{total} bytes)', flush=True)

        for bundle in bundles:
            run_bundle(bundle, progress=progress, data=data)
        return 0
    except KeyboardInterrupt:
        print('INTERRUPTED: partial download retained for resume', file=sys.stderr)
        return 130
    except (DownloadError, OSError, ValueError, tarfile.TarError, urllib.error.URLError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
