"""Sandbox tests: uv run --no-project python -m unittest discover -s tests -v."""

import json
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
import json
import os
from zipfile import ZipFile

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
    if endpoint == 'upload':
        with ZipFile(kwargs['files']['file']) as package:
            members = {entry.filename: entry.file_size for entry in package.infolist()}
        with open(os.environ['PACKAGE_MANIFEST'], 'w') as manifest:
            json.dump(members, manifest)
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
        self.package_manifest = self.root / 'package.json'
        self.find_called = self.root / 'find-called'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self._stub('hostname', 'echo compy-test')
        self._stub('squeue', 'if [[ ! ${JOB_FINISHED:-} || $2 != 12 ]]; then echo RUNNING; fi')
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
        self._stub('find', 'echo "$*" > "$FIND_CALLED"; exit 1')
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
        result = self._run('--check')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('prerequisites passed', result.stdout)
        self.assertFalse(self.old.exists())
        self.assertFalse(self.requests.exists())

    def test_dry_run_is_read_only(self):
        (self.root / '.pacecc').unlink()
        before = self._manifest()
        result = self._run('--dry-run', PACE_PYTHON='/unavailable')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('2 runs examined; 1 eligible for batching, 1 not eligible', result.stdout)
        self.assertIn('Planned local archive:', result.stdout)
        self.assertEqual(before, self._manifest())

    def test_dry_run_and_live_keep_run_when_scheduler_reports_running(self):
        self._assert_scheduler_eligibility(False)

    def test_dry_run_and_live_batch_run_when_scheduler_reports_finished(self):
        self._assert_scheduler_eligibility(True)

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
        oversized = self.finished / 'timing.tar.gz'
        size = 51 * 1024**2
        with oversized.open('wb') as file:
            file.truncate(size)
        extra = self.finished / 'unrelated.gz'
        extra.write_bytes(b'not a PACE artifact')
        active_before = self.large_file.stat()

        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('PACE accepted and parsed the batch', result.stdout)
        self.assertIn('Archive job finished', result.stdout)
        self.assertNotIn('fixture-token', result.stdout)
        batch = self._assert_batch(self.old.glob('*/performance_archive_*'))
        self.assertTrue((batch / REPORT).is_file())
        archived = batch / self.finished.relative_to(self.staging)
        self.assertEqual((archived / oversized.name).stat().st_size, size)
        self.assertEqual((archived / extra.name).read_bytes(), b'not a PACE artifact')
        self.assertEqual(self.large_file.stat(), active_before)
        members = json.loads(self.package_manifest.read_text())
        names = {Path(name).name: length for name, length in members.items()}
        self.assertEqual(names.get(oversized.name), size)
        self.assertEqual(names.get(extra.name), len(b'not a PACE artifact'))
        self.assertNotIn(self.large_file.name, names)
        self.assertFalse((self.staging / 'large-files-removed.txt').exists())

    def test_missing_report_does_not_retry_a_parsed_batch(self):
        result = self._run(REPORT_REPLY='private server response')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('PACE accepted and parsed the batch', result.stdout)
        self.assertIn('Could not save upload report', result.stdout)
        self.assertNotIn('private server response', result.stdout)
        self.assertFalse(list(self.old.glob(f'*/performance_archive_*/{REPORT}')))
        self.assertEqual(len(list(self.old.glob('*/performance_archive_*'))), 1)

    def _assert_scheduler_eligibility(self, finished):
        oversized = self.finished / 'oversized-uncompressed'
        with oversized.open('wb') as file:
            file.truncate(51 * 1024**2)
        legacy_report = self.staging / 'large-files-removed.txt'
        legacy_report.write_text('old cleanup report')
        before = self._manifest()
        env = {'JOB_FINISHED': '1' if finished else ''}

        preview = self._run('--dry-run', **env)
        self.assertEqual(preview.returncode, 0, preview.stdout)
        self.assertIn(f'2 runs examined; {int(finished)} eligible for batching, '
                      f'{2 - int(finished)} not eligible', preview.stdout)
        self.assertEqual(before, self._manifest())

        live = self._run(**env)
        self.assertEqual(live.returncode, 0, live.stdout)
        batch = self._assert_batch(self.old.glob('*/performance_archive_*'))
        archived = batch / oversized.relative_to(self.staging)
        location = archived if finished else oversized
        self.assertEqual(location.stat().st_size, before[oversized][1])
        self.assertFalse((oversized if finished else archived).exists())
        self.assertTrue(self.running.is_dir())
        self.assertEqual(legacy_report.read_text(), 'old cleanup report')

    def _assert_batch(self, batches):
        batches = list(batches)
        self.assertEqual(len(batches), 1)
        batch = batches[0]
        self.assertEqual(len(list(batch.glob('e3sm_perf_archive_compy_*_out.txt'))), 1)
        self.assertFalse((batch / 'large-files-removed.txt').exists())

        return batch

    def _stub(self, name, script):
        path = self.bin / name
        path.write_text(f'#!/bin/bash\n{script}\n')
        path.chmod(0o755)

    def _run(self, *args, **overrides):
        env = {
            'PATH': f'{self.bin}:/usr/bin:/bin', 'HOME': str(self.root),
            'PACE_PYTHON': sys.executable, 'PYTHONPATH': str(self.root / 'client'),
            'REQUEST_LOG': str(self.requests), 'PYTHONDONTWRITEBYTECODE': '1',
            'PACKAGE_MANIFEST': str(self.package_manifest), 'FIND_CALLED': str(self.find_called),
            **overrides,
        }

        result = subprocess.run(
            ['bash', str(self.wrapper), *args], env=env, cwd=self.root,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15,
        )
        self.assertFalse(self.find_called.exists(), result.stdout)

        return result

    def _manifest(self):
        entries = {}
        for path in self.root.rglob('*'):
            info = path.stat()
            entries[path] = (info.st_mode, info.st_size, info.st_mtime_ns)

        return entries

    def _assert_batch_left(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('Batch left in staging', result.stdout)
        self._assert_batch(self.staging.glob('performance_archive_*'))
        self.assertFalse(list(self.old.glob('*/performance_archive_*')))
