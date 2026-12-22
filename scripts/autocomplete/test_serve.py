import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import serve


class ServeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        mock_home = patch.object(serve.Path, 'home', return_value=home)
        mock_home.start()
        self.addCleanup(mock_home.stop)
        dest = 'runtime/b11968-cpu'
        self.runtime = home / 'local-ai-guru-data' / dest
        self.runtime.mkdir(parents=True)
        self.server = self.runtime / 'llama-server'
        self.server.touch(mode=0o755)
        self.model = home / 'model with spaces.gguf'
        self.model.write_bytes(b'GGUF')

    def test_dry_run_does_not_exec(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(serve.os, 'execve') as launch:
            self.assertEqual(serve.main(['--model', str(self.model), '--dry-run']), 0)
        launch.assert_not_called()
        args = json.loads(out.getvalue())
        self.assertEqual(args[:3], [str(self.server), '--model', str(self.model)])
        self.assertEqual(args[args.index('--host') + 1], '127.0.0.1')
        self.assertEqual(args[args.index('--parallel') + 1], '1')
        self.assertIn('--offline', args)
        self.assertEqual(args[args.index('--n-gpu-layers') + 1], '0')
        self.assertEqual(args[args.index('--alias') + 1], 'qwen2.5-coder-base')

    def test_exec_strips_llama_overrides(self):
        with patch.dict(serve.os.environ, {'LLAMA_ARG_HOST': '0.0.0.0'}), patch.object(serve.os, 'execve') as launch:
            serve.main(['--model', str(self.model)])
        self.assertNotIn('LLAMA_ARG_HOST', launch.call_args.args[2])
        self.assertEqual(launch.call_args.args[2]['HF_HUB_OFFLINE'], '1')

    def test_gpu_preset_and_explicit_runtime(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(serve.main(['--model', str(self.model), '--preset', 'gpu',
                                         '--runtime-dir', str(self.runtime), '--dry-run']), 0)
        args = json.loads(out.getvalue())
        self.assertEqual(args[args.index('--n-gpu-layers') + 1], '99')
        self.assertEqual(args[args.index('--alias') + 1], 'qwen2.5-coder-base')

    def test_unknown_preset_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            serve.main(['--model', str(self.model), '--preset', 'bad'])
        self.assertEqual(error.exception.code, 2)

    def test_profiles_are_independent_of_hardware(self):
        for profile, alias in [('sweep', 'sweep-next-edit-1.5b'), ('zeta21', 'zeta2.1')]:
            for preset, layers in [('cpu', '0'), ('gpu', '99')]:
                with self.subTest(profile=profile, preset=preset):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(serve.main(['--model', str(self.model), '--preset', preset,
                                                     '--profile', profile, '--runtime-dir',
                                                     str(self.runtime), '--dry-run']), 0)
                    args = json.loads(out.getvalue())
                    self.assertEqual(args[args.index('--alias') + 1], alias)
                    self.assertEqual(args[args.index('--ctx-size') + 1], '8192')
                    self.assertEqual(args[args.index('--n-gpu-layers') + 1], layers)

    def test_list_profiles_without_model(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(serve.os, 'execve') as launch:
            self.assertEqual(serve.main(['--list-profiles']), 0)
        self.assertIn('zeta21: zeta2.1', out.getvalue())
        launch.assert_not_called()

    def test_sweep_default_resolves_only_pinned_local_file(self):
        manifest = json.loads(serve.MANIFEST.read_text())
        bundle = manifest['bundles']['sweep']
        bundle['assets'][0]['bytes'] = 8
        expected = Path.home() / 'local-ai-guru-data' / bundle['destination'] / bundle['assets'][0]['local_name']
        expected.parent.mkdir(parents=True)
        fixture_manifest = Path.home() / 'manifest.json'
        fixture_manifest.write_text(json.dumps(manifest))
        expected.write_bytes(b'GGUF')
        out = io.StringIO()
        err = io.StringIO()
        with patch.object(serve, 'MANIFEST', fixture_manifest), patch.object(serve.os, 'execve') as launch:
            with contextlib.redirect_stderr(err):
                self.assertEqual(serve.main(['--profile', 'sweep']), 2)
            self.assertIn('rerun scripts/download/autocomplete.py', err.getvalue())
            expected.write_bytes(b'GGUFxxxx')
            with contextlib.redirect_stdout(out):
                self.assertEqual(serve.main(['--profile', 'sweep', '--dry-run']), 0)
        launch.assert_not_called()
        args = json.loads(out.getvalue())
        self.assertEqual(args[args.index('--model') + 1], str(expected))
        self.assertIn('--offline', args)

    def test_managed_qwen_is_explicit_and_checks_sha256(self):
        manifest = json.loads(serve.MANIFEST.read_text())
        bundle = manifest['bundles']['qwen-coder-fim']
        asset = bundle['assets'][0]
        payload = b'GGUFtest'
        asset.update(bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        target = Path.home() / 'local-ai-guru-data' / bundle['destination'] / asset['local_name']
        target.parent.mkdir(parents=True)
        fixture = Path.home() / 'manifest.json'
        fixture.write_text(json.dumps(manifest))
        with patch.object(serve, 'MANIFEST', fixture), patch.object(serve.os, 'execve') as launch:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                serve.main(['--dry-run'])
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(serve.main(['--profile', 'qwen', '--dry-run']), 2)
                target.write_bytes(b'GGUFoops')
                self.assertEqual(serve.main(['--profile', 'qwen', '--dry-run']), 2)
            target.write_bytes(payload)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(serve.main(['--profile', 'qwen', '--dry-run']), 0)
                self.assertIn(str(target), json.loads(out.getvalue()))
        launch.assert_not_called()

    def test_port_default_and_override_keep_loopback_and_offline(self):
        for extra, port in [([], '17808'), (['--port', '17809'], '17809')]:
            with contextlib.redirect_stdout(io.StringIO()) as out, patch.object(serve.os, 'execve') as launch:
                self.assertEqual(serve.main(['--dry-run', '--model', str(self.model), *extra]), 0)
            args = json.loads(out.getvalue())
            self.assertEqual(args[args.index('--host') + 1], '127.0.0.1')
            self.assertEqual(args[args.index('--port') + 1], port)
            self.assertIn('--offline', args)
            launch.assert_not_called()

    def test_invalid_port_refused_before_launch(self):
        for port in ['0', '65536', 'bad']:
            with contextlib.redirect_stderr(io.StringIO()), patch.object(serve.os, 'execve') as launch, \
                    self.assertRaises(SystemExit) as error:
                serve.main(['--model', str(self.model), '--port', port])
            self.assertEqual(error.exception.code, 2)
            launch.assert_not_called()

    def test_bad_gguf_refused(self):
        self.model.write_bytes(b'not gguf')
        with contextlib.redirect_stderr(io.StringIO()), patch.object(serve.os, 'execve') as launch:
            self.assertEqual(serve.main(['--model', str(self.model)]), 2)
        launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
