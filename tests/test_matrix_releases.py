"""Matrix version discovery stays explicit; updates verify the selected source."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import matrix_releases as matrix
sys.path.pop(0)


class MatrixReleasesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.home / 'state'))
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        self.requests = []
        self.installed = '1.0.0-1'
        self.compare = '1'
        self.package = b'fixture signed archive'
        self.primary = matrix.FINGERPRINT
        self.valid_signature = True
        self.trusted = True
        names = ['fw16-ledmatrix-1.0.0-1042-x86_64.pkg.tar.zst',
                 'fw16-ledmatrix-1.0.0-1042-x86_64.pkg.tar.zst.sig',
                 'matrix-studio-release.asc', 'SHA256SUMS']
        self.assets = [dict(id=i + 1, name=name, size=100) for i, name in enumerate(names)]
        self.metadata = dict(tag_name='v1.0.0', draft=False, prerelease=False, assets=self.assets)
        self.downloads = {
            1: self.package, 2: b'signature', 3: b'key',
            4: (hashlib.sha256(self.package).hexdigest() + '  ' + names[0] + '\n').encode(),
        }
        self.aur_data = dict(results=[])
        self.client = matrix.MatrixReleases(self.home, run=self.command, fetch=self.fetch,
                                            aur_fetch=lambda: self.aur_data)

    def fetch(self, endpoint, limit):
        self.requests.append(endpoint)
        if endpoint.endswith('/latest'):
            return json.dumps(self.metadata).encode()
        return self.downloads[int(endpoint.rsplit('/', 1)[1])]

    def command(self, argv, **kwargs):
        self.calls.append(argv)
        stdout, stderr, code = '', '', 0
        if argv[:2] == ['pacman', '-Q']:
            if self.installed:
                stdout = 'fw16-ledmatrix ' + self.installed + '\n'
            else:
                code, stderr = 1, "error: package 'fw16-ledmatrix' was not found"
        elif argv[0] == 'vercmp':
            stdout = self.compare
        elif argv[0] == 'gpg':
            if 'show-only' in argv:
                stdout = f'pub:-:255:22:key::::::\nfpr:::::::::{self.primary}:\n'
            elif '--verify' in argv:
                stdout = f'[GNUPG:] VALIDSIG SUBKEY 2026-01-01 1 0 4 0 22 8 00 {self.primary}\n'
                code = 0 if self.valid_signature else 1
        elif argv[:2] == ['pacman', '-Qp']:
            stdout = 'fw16-ledmatrix 1.0.0-1042\n'
        elif argv[0] == 'pacman-key':
            code = 0 if self.trusted else 1
        elif argv[:3] == ['sudo', 'pacman', '-U']:
            self.installed = '1.0.0-1042'
            self.compare = '0'
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    def test_open_and_status_never_fetch_and_newer_package_revision_flags_drift(self):
        self.assertEqual(self.client.status()['state'], 'UNKNOWN')
        self.assertFalse(self.requests)
        self.client.check()
        self.requests.clear()
        status = self.client.status()
        self.assertEqual(status['state'], 'DRIFT')
        self.assertEqual(status['available'], '1.0.0-1042')
        self.assertFalse(self.requests)
        self.assertIn(['vercmp', '1.0.0-1042', '1.0.0-1'], self.calls)

    def test_current_or_newer_installed_version_never_downgrades(self):
        self.client.check()
        for value in ('0', '-1'):
            self.compare = value
            self.assertEqual(self.client.status()['state'], 'OK')
        with self.assertRaisesRegex(matrix.ReleaseError, 'downgrade'):
            self.client.install(self.client.cached(), lambda message: True)
        self.assertFalse(any(argv[0] == 'sudo' for argv in self.calls))

    def test_verified_github_install_uses_reviewed_asset_ids_then_audit_clears(self):
        release = self.client.check()
        self.metadata['assets'] = []
        self.client.install(release, lambda message: True)
        self.assertIn(['sudo', 'pacman', '-U', '--', unittest.mock.ANY], self.calls)
        self.assertEqual(self.client.status()['state'], 'OK')
        self.assertFalse(any(argv[0] == 'systemctl' for argv in self.calls))

    def test_tampered_package_or_signature_or_rotated_key_never_reaches_sudo(self):
        release = self.client.check()
        for failure in ('checksum', 'signature', 'key'):
            with self.subTest(failure=failure):
                self.calls.clear()
                self.downloads[1] = b'changed' if failure == 'checksum' else self.package
                self.valid_signature = failure != 'signature'
                self.primary = '0' * 40 if failure == 'key' else matrix.FINGERPRINT
                with self.assertRaises(matrix.ReleaseError):
                    self.client.install(release, lambda message: True)
                self.assertFalse(any(argv[0] == 'sudo' for argv in self.calls))

    def test_first_pacman_key_trust_needs_separate_approval(self):
        release = self.client.check()
        self.trusted = False
        with self.assertRaisesRegex(matrix.ReleaseError, 'not approved'):
            self.client.install(release, lambda message: False)
        self.assertFalse(any(argv[0] == 'sudo' for argv in self.calls))
        self.client.install(release, lambda message: True)
        self.assertIn(['sudo', 'pacman-key', '--lsign-key', matrix.FINGERPRINT], self.calls)

    def test_failed_check_replaces_stale_claim_with_unknown(self):
        self.client.check()
        self.metadata['assets'] = []
        with self.assertRaises(matrix.ReleaseError):
            self.client.check()
        with self.assertRaises(matrix.ReleaseError):
            self.client.status()

    def test_source_change_requires_new_explicit_check(self):
        self.client.check()
        with self.assertRaisesRegex(matrix.ReleaseError, 'source changed'):
            self.client.status('aur')

    def test_aur_is_preferred_when_published_and_installs_only_with_review(self):
        self.aur_data['results'] = [dict(Name='fw16-ledmatrix', Version='1.1.0-1',
                                       URL='https://github.com/' + matrix.REPO, Maintainer='fixture')]
        release = self.client.check()
        self.assertEqual(release['source'], 'aur')
        self.assertTrue(any(path.endswith('/latest') for path in self.requests))
        self.assertEqual(self.client.status()['state'], 'DRIFT')
        with self.assertRaises(matrix.ReleaseError):
            self.client.install(release, lambda message: False)
        self.assertFalse(any(argv[0] == 'yay' for argv in self.calls))
        self.client.install(release, lambda message: True)
        self.assertIn(['yay', '-S', '--needed', '--', 'fw16-ledmatrix'], self.calls)
        self.assertFalse(any('--noconfirm' in argv for argv in self.calls))

    def test_pinned_github_source_ignores_aur_and_pinned_aur_never_falls_back(self):
        self.client.aur_fetch = lambda: self.fail('GitHub mode must not query AUR')
        self.assertEqual(self.client.check('github')['source'], 'github')
        self.client.aur_fetch = lambda: dict(results=[])
        with self.assertRaises(matrix.ReleaseError):
            self.client.check('aur')

    def test_same_name_aur_package_with_different_upstream_is_rejected(self):
        self.aur_data['results'] = [dict(Name='fw16-ledmatrix', Version='1.1.0-1',
                                       URL='https://example.com/unrelated', Maintainer='fixture')]
        with self.assertRaises(matrix.ReleaseError):
            self.client.check()

    def test_changed_aur_version_requires_another_review_not_a_silent_upgrade(self):
        self.aur_data['results'] = [dict(Name='fw16-ledmatrix', Version='1.1.0-1',
                                       URL='https://github.com/' + matrix.REPO, Maintainer='fixture')]
        release = self.client.check()
        self.aur_data['results'][0]['Version'] = '1.2.0-1'
        with self.assertRaisesRegex(matrix.ReleaseError, 'changed since'):
            self.client.install(release, lambda message: True)
        self.assertFalse(any(argv[0] == 'yay' for argv in self.calls))

    def test_auto_uses_newer_github_release_when_aur_trails(self):
        self.aur_data['results'] = [dict(Name='fw16-ledmatrix', Version='0.9.0-1',
                                       URL='https://github.com/' + matrix.REPO, Maintainer='fixture')]
        self.compare = '-1'
        self.assertEqual(self.client.check()['source'], 'github')

    @unittest.skipUnless(shutil.which('gpg'), 'gpg required for isolated real signature validation')
    def test_real_gpg_verifies_fixture_signature_and_rejects_tampering(self):
        signing = self.home / 'signing'
        signing.mkdir(mode=0o700)
        def gpg(*args):
            result = subprocess.run(
                ['gpg', '--homedir', str(signing), '--batch', '--pinentry-mode', 'loopback',
                 '--passphrase', '', *args], capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            return result.stdout
        gpg('--quick-generate-key', 'Fixture <fixture@example.invalid>', 'ed25519', 'sign', '1d')
        listing = gpg('--with-colons', '--list-keys').decode()
        fingerprint = next(row.split(':')[9] for row in listing.splitlines() if row.startswith('fpr:'))
        archive = self.home / 'fixture.pkg'
        archive.write_bytes(self.package)
        gpg('--detach-sign', str(archive))
        self.downloads[2] = archive.with_suffix('.pkg.sig').read_bytes()
        self.downloads[3] = gpg('--armor', '--export', fingerprint)
        original = self.client.run
        def command(argv, **kwargs):
            if argv[0] == 'gpg':
                return subprocess.run(argv, **kwargs)
            return original(argv, **kwargs)
        self.client.run = command
        with patch.object(matrix, 'FINGERPRINT', fingerprint):
            release = self.client.check()
            self.client.install(release, lambda message: True)
            self.calls.clear()
            self.downloads[2] = b'not a signature'
            with self.assertRaisesRegex(matrix.ReleaseError, 'signature verification'):
                self.client.install(release, lambda message: True)
            self.assertFalse(any(argv[0] == 'sudo' for argv in self.calls))
