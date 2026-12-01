"""Sandbox tests: uv run --no-project python -m unittest discover -s tests -v."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
REPORT = 'pace-test-user-2026-11-30-23:06:00.log'

# Runs in the copied uploader, never contacts GitHub or PACE.
MOCK_REQUESTS = '''
import os

class RequestException(Exception):
    pass

class Response:
    status_code = 200
    def __init__(self, text):
        self.text = text
    def raise_for_status(self):
        pass
    def json(self):
        return {'login': 'test-user'}

def get(url, **kwargs):
    return Response('')

def post(url, **kwargs):
    endpoint = url.rsplit('/', 1)[1]
    with open(os.environ['REQUEST_LOG'], 'a') as log:
        print(endpoint, file=log)
    return Response({
        'userauth': 'validuser',
        'upload': os.environ.get('UPLOAD_REPLY', 'complete'),
        'fileparse': os.environ.get('PARSE_REPLY', 'success/pace-test-user-2026-11-30-23:06:00.log'),
        'downloadlog': os.environ.get('REPORT_REPLY', '* PACE Report *'),
    }[endpoint])
'''


class CompyArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='pace-archive-test-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.staging = self.root / 'staging'
        self.old = self.root / 'old'
        self.requests = self.root / 'requests.log'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self._stub('hostname', 'echo compy-test')
        self._stub('squeue', 'echo RUNNING')
        utils = self.root / 'portal/utils'
        utils.mkdir(parents=True)
        client = self.root / 'client'
        client.mkdir()
        self.wrapper = utils / 'compy_pace.sh'
        self.wrapper.write_text(
            (ROOT / 'portal/utils/compy_pace.sh').read_text()
            .replace('/compyfs/performance_archive', str(self.staging))
            .replace('/compyfs/OLD_PERF', str(self.old))
            .replace('/usr/bin/squeue', str(self.bin / 'squeue'))
        )
        shutil.copyfile(ROOT / 'portal/utils/pace_archive.sh', utils / 'pace_archive.sh')
        (utils / 'e3sm_perf_archive.perl').write_text(
            (ROOT / 'portal/utils/e3sm_perf_archive.perl').read_text()
            .replace('hostname;', '"compy-test";')
            .replace(r'^\/compyfs\/\S*', r'^\/\S*')
            .replace('/usr/bin/squeue', str(self.bin / 'squeue'))
        )
        shutil.copyfile(ROOT / 'client/pace-upload3', client / 'pace-upload3')
        (client / 'requests.py').write_text(MOCK_REQUESTS)
        (self.root / '.pacecc').write_text('[GITHUB]\nusername = test-user\ntoken = fixture-token\n')
        self._stub('sleep', 'exec /bin/sleep 0.1')
        self._stub('find', '''
if [[ $* == *-printf* ]]; then
    # GNU find -printf is unavailable on macOS. Report sizes using the same filter.
    /usr/bin/find . -type f -size +50M -exec sh -c 'for path do wc -c < "$path" || exit; done' sh {} + || exit
else
    /bin/sleep 0.35
    if [[ $* == *'ls -lh'* && ${SCAN_FAIL:-} ]]; then
        echo 'find: test fixture: Input/output error' >&2
        exit 1
    fi
    exec /usr/bin/find "$@"
fi
if [[ $* == *-printf* && ${SCAN_FAIL:-} ]]; then
    echo 'find: test fixture: Input/output error' >&2
    exit 1
fi
''')
        self.finished = self.staging / 'user/case/12.261130-230600'
        self.running = self.staging / 'user/case/13.261130-230600'
        self.finished.mkdir(parents=True)
        self.running.mkdir()
        for name in ['CaseStatus.12.261130-230600.gz', 'timing.tar.gz', 'e3sm_timing.gz', 'GIT_DESCRIBE.gz']:
            (self.finished / name).touch()
        self.large_file = self.running / 'large-file'
        with self.large_file.open('wb') as file:
            file.truncate(51 * 1024**2)

    def test_check_does_not_scan(self):
        result = self._run('--check', SCAN_FAIL='1')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('prerequisites passed', result.stdout)
        self.assertFalse(self.old.exists())
        self.assertFalse(self.requests.exists())

    def test_dry_run_is_read_only(self):
        (self.root / '.pacecc').unlink()
        before = self._manifest()
        result = self._run('--dry-run', PACE_PYTHON='/unavailable')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Would delete: 1 file, 53477376 bytes', result.stdout)
        self.assertIn('Before cleanup: 2 runs examined; 1 eligible for batching, 1 not eligible', result.stdout)
        self.assertIn('Planned local archive:', result.stdout)
        self.assertEqual(before, self._manifest())

    def test_dry_run_labels_eligibility_that_changes_after_cleanup(self):
        oversized = self.finished / 'oversized-uncompressed'
        with oversized.open('wb') as file:
            file.truncate(51 * 1024**2)

        preview = self._run('--dry-run')
        self.assertEqual(preview.returncode, 0, preview.stdout)
        self.assertIn('Before cleanup: 2 runs examined; 0 eligible for batching', preview.stdout)
        self.assertTrue(oversized.exists())

        live = self._run()
        self.assertEqual(live.returncode, 0, live.stdout)
        self.assertIn('Preparing 1 eligible experiments', live.stdout)

    def test_dry_run_labels_partial_scan(self):
        before = self._manifest()
        result = self._run('--dry-run', SCAN_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Partial cleanup count:', result.stdout)
        self.assertNotIn('Planned local archive:', result.stdout)
        self.assertEqual(before, self._manifest())

    def test_scan_error_stops_before_deletion_and_shows_progress(self):
        result = self._run(SCAN_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('List files over 50 MiB: still running', result.stdout)
        self.assertIn('Input/output error', result.stdout)
        self.assertIn('deletion, processing, and upload did not run', result.stdout)
        self.assertTrue(self.large_file.exists())
        self.assertTrue(self.finished.exists())
        self.assertFalse(self.requests.exists())

    def test_rejected_upload_stays_in_staging(self):
        result = self._run(UPLOAD_REPLY='private server response')
        self.assertEqual(self.requests.read_text().split(), ['userauth', 'upload'])
        self.assertIn('PACE did not accept the batch', result.stdout)
        self.assertNotIn('private server response', result.stdout)
        self._assert_batch_left(result)

    def test_parse_failure_stays_in_staging(self):
        result = self._run(PARSE_REPLY=f'fail/{REPORT}')
        self.assertIn('did not confirm successful parsing', result.stdout)
        self.assertIn('Upload report saved', result.stdout)
        self._assert_batch_left(result)

    def test_no_eligible_experiments_is_not_failure(self):
        (self.finished / 'GIT_DESCRIBE.gz').unlink()
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('nothing uploaded', result.stdout)
        self.assertEqual(self.requests.read_text().split(), ['userauth'])
        self.assertEqual(len(list(self.old.glob('*/performance_archive_*'))), 1)

    def test_live_run_leaves_symlinked_staging_paths_and_targets_untouched(self):
        external_run = self.root / 'external-run'
        self.finished.rename(external_run)
        external_case = self.root / 'external-case'
        external_user = self.root / 'external-user'
        shutil.copytree(external_run, external_case / self.finished.name)
        shutil.copytree(external_run, external_user / 'case' / self.finished.name)
        links = {
            self.finished: external_run,
            self.staging / 'linked-case-user/case': external_case,
            self.staging / 'linked-user': external_user,
        }
        for link, target in links.items():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target, target_is_directory=True)

        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('nothing uploaded', result.stdout)
        self.assertEqual(self.requests.read_text().split(), ['userauth'])
        for link, target in links.items():
            self.assertEqual(os.readlink(link), str(target))
            self.assertTrue(list(target.rglob('CaseStatus.*.gz')))

    def test_success_archives_batch_and_report(self):
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('PACE accepted and parsed the batch', result.stdout)
        self.assertIn('Archive job finished', result.stdout)
        self.assertNotIn('fixture-token', result.stdout)
        self.assertEqual(len(list(self.old.glob(f'*/performance_archive_*/{REPORT}'))), 1)
        self.assertFalse(self.large_file.exists())
        self.assertTrue(self.running.is_dir())

    def test_missing_report_does_not_retry_a_parsed_batch(self):
        result = self._run(REPORT_REPLY='private server response')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('PACE accepted and parsed the batch', result.stdout)
        self.assertIn('Could not save upload report', result.stdout)
        self.assertNotIn('private server response', result.stdout)
        self.assertFalse(list(self.old.glob(f'*/performance_archive_*/{REPORT}')))
        self.assertEqual(len(list(self.old.glob('*/performance_archive_*'))), 1)

    def _stub(self, name, script):
        path = self.bin / name
        path.write_text(f'#!/bin/bash\n{script}\n')
        path.chmod(0o755)

    def _run(self, *args, **overrides):
        env = {
            'PATH': f'{self.bin}:/usr/bin:/bin', 'HOME': str(self.root),
            'PACE_PYTHON': sys.executable, 'PYTHONPATH': str(self.root / 'client'),
            'REQUEST_LOG': str(self.requests), 'PYTHONDONTWRITEBYTECODE': '1',
            **overrides,
        }

        return subprocess.run(
            ['bash', str(self.wrapper), *args], env=env, cwd=self.root,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15,
        )

    def _manifest(self):
        entries = {}
        for path in self.root.rglob('*'):
            info = path.stat()
            entries[path] = (info.st_mode, info.st_size, info.st_mtime_ns)

        return entries

    def _assert_batch_left(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('Batch left in staging', result.stdout)
        self.assertEqual(len(list(self.staging.glob('performance_archive_*'))), 1)
        self.assertFalse(list(self.old.glob('*/performance_archive_*')))
