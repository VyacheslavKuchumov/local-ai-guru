import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import doctor


class DoctorTests(unittest.TestCase):
    def call(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = doctor.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def setUp(self):
        for name, value in [('system', 'Linux'), ('machine', 'x86_64')]:
            p = patch.object(doctor.platform, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_missing_runtime_explains_selected_install_without_running_process(self):
        with patch.object(Path, 'is_dir', return_value=False), patch.object(doctor.subprocess, 'run') as command:
            code, out, err = self.call()
            self.assertEqual(code, 2)
            self.assertIn('runtime/b11968-cpu', out)
            self.assertIn('autocomplete.py --preset cpu', err)
            code, out, err = self.call('--preset', 'gpu')
            self.assertEqual(code, 2)
            self.assertIn('runtime/b11968-cuda12.8', out)
            self.assertIn('autocomplete.py --preset gpu', err)
        command.assert_not_called()

    def test_openmp_missing_reports_ubuntu_package(self):
        failed = subprocess.CompletedProcess([], 127, stdout='',
            stderr='llama-server: error while loading shared libraries: libgomp.so.1: cannot open shared object file')
        with patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'is_file', return_value=True), \
                patch.object(doctor.os, 'access', return_value=True), patch.object(doctor, 'ubuntu', return_value=True), \
                patch.object(doctor, 'runtime_files', return_value=(Path('/runtime/llama-server'), ['/runtime/lib'])), patch.object(doctor, 'backend_files', return_value=[]), \
                patch.object(doctor.subprocess, 'run', return_value=failed) as command:
            code, _, err = self.call()
        self.assertEqual(code, 1)
        self.assertIn('sudo apt update && sudo apt install -y libgomp1', err)
        args = command.call_args.args[0]
        self.assertEqual(args[1:], ['--list', '/runtime/llama-server'])
        self.assertEqual(command.call_args.kwargs['env']['LD_LIBRARY_PATH'], '/runtime/lib')
        self.assertNotIn('LD_PRELOAD', command.call_args.kwargs['env'])

    def test_backend_discovery_requires_selected_families_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cpu = root / 'libggml-cpu-haswell.so'
            cpu.write_bytes(b'\x7fELF')
            (root / 'libggml-cpu.so.0').symlink_to(cpu.name)
            (root / 'other.so').write_bytes(b'ignored')
            self.assertEqual(doctor.backend_files(root, [str(root)], 'cpu'), [cpu])
            with self.assertRaisesRegex(ValueError, 'cuda backend is missing'):
                doctor.backend_files(root, [str(root)], 'gpu')
            cuda = root / 'libggml-cuda.so'
            cuda.write_bytes(b'\x7fELF')
            self.assertEqual(doctor.backend_files(root, [str(root)], 'gpu'), [cpu, cuda])

    def test_server_resolves_but_dynamic_cpu_backend_needs_openmp(self):
        backend = Path('/runtime/libggml-cpu-haswell.so')
        ok = subprocess.CompletedProcess([], 0, stdout='', stderr='')
        missing = subprocess.CompletedProcess([], 127, stdout='', stderr=(
            'error while loading shared libraries: libgomp.so.1: cannot open shared object file'))
        with patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'is_file', return_value=True), \
                patch.object(doctor.os, 'access', return_value=True), patch.object(doctor, 'ubuntu', return_value=True), \
                patch.object(doctor, 'runtime_files', return_value=(Path('/runtime/llama-server'), ['/runtime'])), \
                patch.object(doctor, 'backend_files', return_value=[backend]), \
                patch.object(doctor.subprocess, 'run', side_effect=[ok, missing]) as command:
            code, out, err = self.call()
        self.assertEqual(code, 1)
        self.assertIn(backend.name, err)
        self.assertIn('sudo apt update && sudo apt install -y libgomp1', err)
        self.assertNotIn('Shared libraries resolve', out)
        self.assertEqual([call.args[0][-1] for call in command.call_args_list],
                         ['/runtime/llama-server', str(backend)])

    def test_gpu_loader_success_does_not_claim_hardware_works(self):
        ok = subprocess.CompletedProcess([], 0, stdout='libgomp.so.1 => /lib/libgomp.so.1', stderr='')
        with patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'is_file', return_value=True), \
                patch.object(doctor.os, 'access', return_value=True), \
                patch.object(doctor, 'runtime_files', return_value=(Path('/runtime/llama-server'), [])), patch.object(doctor, 'backend_files', return_value=[]), \
                patch.object(doctor.subprocess, 'run', return_value=ok):
            code, out, _ = self.call('--preset', 'gpu')
        self.assertEqual(code, 0)
        self.assertIn('nvidia-smi', out)

    def test_unsupported_platform_short_circuits(self):
        with patch.object(doctor.platform, 'system', return_value='Windows'), \
                patch.object(doctor.subprocess, 'run') as command:
            code, _, err = self.call()
        self.assertEqual(code, 2)
        self.assertIn('inside WSL', err)
        command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
