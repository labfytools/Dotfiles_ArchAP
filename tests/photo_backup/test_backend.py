"""Sauvegarde photos : tout se passe dans des dossiers temporaires, sans vrai SSD."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(os.environ.get('LABFY_PHOTO_BACKUP_SCRIPT') or
              Path(__file__).resolve().parents[2] / 'bin/.local/bin/labfy-photo-backup')


def load():
    loader = importlib.machinery.SourceFileLoader('labfy_photo_backup', str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    module.__dict__['__file__'] = str(SCRIPT)
    loader.exec_module(module)
    return module


@unittest.skipUnless(shutil.which('rsync') and Path('/dev/shm').is_dir(), 'rsync et /dev/shm requis')
class BackupTest(unittest.TestCase):
    def setUp(self):
        import sys
        sys.dont_write_bytecode = True
        self.m = load()
        # La source et le « SSD » doivent être sur deux systèmes de fichiers.
        self.home = Path(tempfile.mkdtemp(prefix='labfy-pb-', dir='/var/tmp'))
        self.ssd = Path(tempfile.mkdtemp(prefix='labfy-pb-', dir='/dev/shm'))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.ssd, True)
        self.source = self.home / 'Photos'
        (self.source / 'été 2026').mkdir(parents=True)
        for index in range(12):
            (self.source / 'été 2026' / f'IMG_{index:02}.raf').write_bytes(bytes([index]) * 50_000)
        self.config = {'version': 1, 'source': str(self.source), 'uuid': '1234-ABCD',
                       'label': 'TEST', 'state_dir': str(self.home / 'state')}
        def open_destination(config):
            return os.open(self.ssd, os.O_RDONLY | os.O_DIRECTORY), {'mount_id': 1}
        for name, value in {
                'open_destination': open_destination,
                'probe': lambda config: {'disk_present': True, 'mounted': True, 'mount_id': 1,
                                         'mountpoint': str(self.ssd), 'usb_speed_mbps': 5000.0},
                'notify': lambda *args, **kwargs: None,
                'RECHECK_BYTES': 0}.items():
            patcher = mock.patch.object(self.m, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Aucun vrai catalogue darktable ou digiKam.
        patcher = mock.patch.object(self.m.Path, 'home', staticmethod(lambda: self.home))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_backup(self, full=False):
        read = []
        digest = self.m.digest
        def spy(path, expected=None, reread=False):
            if reread:
                read.append(Path(path).name)
            return digest(path, expected, reread)
        with mock.patch.object(self.m, 'digest', spy):
            code = self.m.run_backup(self.config, full)
        return code, sorted(read)

    def status(self):
        return self.m.get_status(self.config)

    def copy(self, index):
        return self.ssd / 'Phototheque/été 2026' / f'IMG_{index:02}.raf'

    def corrupt(self, index):
        """Altère la copie sans changer ni taille ni date."""
        info = self.copy(index).stat()
        self.copy(index).write_bytes(b'x' * info.st_size)
        os.utime(self.copy(index), ns=(info.st_atime_ns, info.st_mtime_ns))

    def test_first_run_checks_everything_then_only_changes(self):
        code, read = self.run_backup()
        self.assertEqual((code, len(read)), (0, 12))
        self.assertEqual(self.run_backup(), (0, []))
        (self.source / 'nouvelle.raf').write_bytes(b'n' * 1000)
        self.assertEqual(self.run_backup(), (0, ['nouvelle.raf']))
        manifest = max((self.ssd / 'Verifications').glob('*.jsonl'), key=lambda p: p.stat().st_mtime_ns)
        self.assertEqual(len(manifest.read_text().splitlines()), 13)

    def test_source_change_with_same_size_and_date_is_seen(self):
        self.run_backup()
        path = self.source / 'été 2026/IMG_03.raf'
        info = path.stat()
        path.write_bytes(b'z' * info.st_size)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        code, read = self.run_backup()
        self.assertEqual((code, set(read)), (0, {'IMG_03.raf'}))
        self.assertEqual(self.copy(3).read_bytes(), path.read_bytes())
        self.assertEqual(len(list((self.ssd / 'Historique').rglob('IMG_03.raf'))), 1)

    def test_missing_or_truncated_copy_is_restored(self):
        self.run_backup()
        self.copy(1).unlink()
        self.copy(2).write_bytes(b'court')
        self.assertEqual(self.run_backup(), (0, ['IMG_01.raf', 'IMG_02.raf']))
        self.assertEqual(self.copy(2).stat().st_size, 50_000)

    def test_full_run_repairs_silent_corruption(self):
        self.run_backup()
        self.corrupt(5)
        self.assertEqual(self.run_backup(), (0, []))  # limite assumée du mode rapide
        code, read = self.run_backup(full=True)
        self.assertEqual((code, len(read)), (0, 13))  # 12 + la relecture après réparation
        self.assertEqual(self.copy(5).read_bytes(), bytes([5]) * 50_000)

    def test_rotation_reads_every_file_over_time(self):
        self.run_backup()
        self.corrupt(9)
        seen = set()
        with mock.patch.object(self.m, 'RECHECK_BYTES', 100_000):
            for turn in range(6):
                with mock.patch.object(self.m, 'utcnow', lambda: f'2099-01-0{turn + 1}T00:00:00+00:00'):
                    code, read = self.run_backup()
                self.assertEqual(code, 0)
                self.assertLessEqual(len(set(read)), 2)
                seen.update(read)
        self.assertEqual(len(seen), 12)
        self.assertEqual(self.copy(9).read_bytes(), bytes([9]) * 50_000)

    def test_failure_leaves_no_stale_trust(self):
        self.run_backup()
        (self.source / 'nouvelle.raf').write_bytes(b'n' * 1000)
        def broken(*args):
            raise OSError('SSD débranché')
        with mock.patch.object(self.m, 'verify_files', broken):
            self.assertEqual(self.m.run_backup(self.config), 1)
        status = self.status()
        self.assertEqual(status['phase'], 'error')
        self.assertIn('ERREUR : SSD débranché', status['activity'][-1])
        self.assertEqual(self.run_backup(), (0, ['nouvelle.raf']))

    def test_permanent_mismatch_is_an_error(self):
        real = self.m.digest
        def lying(path, expected=None, reread=False):
            value = real(path, expected, reread)
            return ('0' * 64, value[1]) if reread and Path(path).name == 'IMG_04.raf' else value
        with mock.patch.object(self.m, 'digest', lying):
            self.assertEqual(self.m.run_backup(self.config), 1)
        self.assertIn('IMG_04.raf', self.status()['error'])
        self.assertIsNone(self.status()['last_success'])

    def test_damaged_ledger_means_full_check(self):
        self.run_backup()
        for content in ('{', '[]', '{"version": 1, "files": 3}'):
            ledger = Path(self.config['state_dir']) / 'verified-1234-ABCD.json'
            ledger.write_text(content)
            code, read = self.run_backup()
            self.assertEqual((code, len(read)), (0, 12))

    def test_activity_names_files_and_status_stays_json(self):
        self.run_backup()
        activity = '\n'.join(self.status()['activity'])
        self.assertIn('→ été 2026/IMG_00.raf', activity)
        self.assertIn('✓ été 2026/IMG_11.raf', activity)
        self.assertIn('Terminé', activity)
        json.dumps(self.status())
        saved = json.loads((Path(self.config['state_dir']) / 'status.json').read_text())
        self.assertNotIn('activity', saved)
        self.assertEqual(saved['progress_percent'], 100)


if __name__ == '__main__':
    unittest.main()
