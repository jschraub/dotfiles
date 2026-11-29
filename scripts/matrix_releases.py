"""Explicit GitHub release checks and signed Matrix Studio package updates."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request

REPO = 'jschraub/fw16-ledmatrix'
FINGERPRINT = 'E690112A479B5E66E2871D0B0BC74A502CD91654'
PACKAGE = re.compile(r'^fw16-ledmatrix-([0-9][A-Za-z0-9.+_]*-[0-9]+)-x86_64\.pkg\.tar\.zst$')


class ReleaseError(RuntimeError):
    pass


class MatrixReleases:
    def __init__(self, home, run=None, fetch=None, aur_fetch=None):
        self.home = Path(home)
        self.run = run or subprocess.run
        self.fetch = fetch or self.github
        self.aur_fetch = aur_fetch or self.aur
        state = Path(os.environ.get('XDG_STATE_HOME') or self.home / '.local/state')
        self.cache = state / 'atelier/matrix-release.json'

    @staticmethod
    def aur():
        try:
            request = urllib.request.Request(
                'https://aur.archlinux.org/rpc/v5/info?arg[]=fw16-ledmatrix',
                headers={'User-Agent': 'atelier-dotfiles-updater'})
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024:
                raise ValueError()
            return json.loads(data)
        except (OSError, ValueError):
            raise ReleaseError('Cannot check the AUR. Cached versions were not assumed current.') from None

    def github(self, endpoint, limit):
        # gh supplies the user's existing authentication, including private repos.
        # Never print transport errors, which can contain credential-bearing URLs.
        try:
            with tempfile.TemporaryFile() as output:
                result = self.run(
                    ['gh', 'api', endpoint, '-H', 'Accept: application/octet-stream'
                     if '/assets/' in endpoint else 'Accept: application/vnd.github+json'],
                    stdout=output, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                    timeout=180 if limit > 1024 * 1024 else 30)
                output.seek(0)
                data = output.read(limit + 1)
            if result.returncode or len(data) > limit:
                raise ReleaseError('Matrix release download failed or exceeded its size limit.')
            return data
        except (OSError, subprocess.SubprocessError):
            raise ReleaseError('Cannot reach Matrix Studio releases. Check GitHub authentication/network; nothing was retried.') from None

    def asset(self, asset, limit):
        if (not isinstance(asset, dict) or type(asset.get('id')) is not int
                or asset['id'] <= 0 or type(asset.get('size')) is not int
                or not 0 < asset['size'] <= limit):
            raise ReleaseError('Invalid Matrix release asset metadata.')
        return self.fetch(f'repos/{REPO}/releases/assets/{asset["id"]}', limit)

    def validate(self, release):
        if not isinstance(release, dict):
            raise ReleaseError('Invalid cached Matrix release.')
        if (not isinstance(release.get('checked_at'), str) or not release['checked_at']
                or release.get('source', 'github') not in ('github', 'aur')):
            raise ReleaseError('Invalid cached Matrix release source or check time.')
        if release.get('source') == 'aur':
            if (not isinstance(release.get('version'), str)
                    or not re.fullmatch(r'[0-9][A-Za-z0-9.+_:~-]*', release['version'])
                    or not isinstance(release.get('maintainer'), str) or not release['maintainer']
                    or release.get('package') != 'fw16-ledmatrix'):
                raise ReleaseError('Invalid cached Matrix AUR package.')
            return release
        package = release.get('package', {})
        if not isinstance(package, dict) or not isinstance(package.get('name'), str):
            raise ReleaseError('Invalid cached Matrix package.')
        match = PACKAGE.fullmatch(package['name'])
        if (not match or release.get('version') != match[1]
                or release.get('fingerprint') != FINGERPRINT
                or not isinstance(release.get('sha256'), str)
                or not re.fullmatch(r'[a-f0-9]{64}', release['sha256'])):
            raise ReleaseError('Invalid Matrix release version, checksum or signing key.')
        for field in ('package', 'signature', 'key'):
            asset = release.get(field, {})
            if (not isinstance(asset, dict) or type(asset.get('id')) is not int or asset['id'] <= 0
                    or type(asset.get('size')) is not int or not 0 < asset['size'] <=
                    (512 * 1024 * 1024 if field == 'package' else 128 * 1024)):
                raise ReleaseError('Invalid cached Matrix release assets.')
        if (release['signature'].get('name') != package['name'] + '.sig'
                or release['key'].get('name') != 'matrix-studio-release.asc'):
            raise ReleaseError('Matrix release signature/key assets do not match.')
        return release

    def cached(self, source='auto'):
        try:
            record = json.loads(self.cache.read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            raise ReleaseError('Cannot read cached Matrix release. Check for updates again.') from None
        if not isinstance(record, dict):
            raise ReleaseError('Invalid cached Matrix release.')
        if record.get('requested_source', 'auto') != source:
            raise ReleaseError('Matrix package source changed. Select Check for updates.')
        if record.get('error'):
            raise ReleaseError(record['error'])
        return self.validate(record)

    def save(self, record):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', dir=self.cache.parent, delete=False) as output:
            path = Path(output.name)
            try:
                json.dump(record, output)
                output.flush()
                os.replace(path, self.cache)
            finally:
                path.unlink(missing_ok=True)

    def check(self, source='auto'):
        try:
            aur_record = None
            if source not in ('auto', 'github', 'aur'):
                raise ReleaseError('Unknown Matrix package source.')
            if source != 'github':
                aur = self.aur_fetch()
                results = aur['results']
                if len(results) == 1 and results[0].get('Name') == 'fw16-ledmatrix':
                    package = results[0]
                    # Do not select a same-name package pointing at a different upstream.
                    if (package.get('URL', '').removesuffix('.git').rstrip('/') != f'https://github.com/{REPO}'
                            or not package.get('Maintainer')):
                        raise ReleaseError('Matrix AUR upstream or maintainer needs review.')
                    aur_record = self.validate(dict(
                        source='aur', requested_source=source, package='fw16-ledmatrix',
                        version=package['Version'], maintainer=package['Maintainer'],
                        checked_at=datetime.now(timezone.utc).isoformat()))
                    if source == 'aur':
                        self.save(aur_record)
                        return aur_record
                elif results or source == 'aur':
                    raise ReleaseError('fw16-ledmatrix is not available from AUR.')
            data = json.loads(self.fetch(f'repos/{REPO}/releases/latest', 1024 * 1024))
            if data.get('draft') or data.get('prerelease'):
                raise ReleaseError('Matrix release is not a stable published release.')
            assets = data['assets']
            packages = [a for a in assets if PACKAGE.fullmatch(a.get('name', ''))]
            if len(packages) != 1:
                raise ReleaseError('Matrix release needs exactly one x86-64 Arch package.')
            package = packages[0]
            def named(name):
                found = [a for a in assets if a.get('name') == name]
                if len(found) != 1:
                    raise ReleaseError('Matrix release is missing its checksum, signature or key.')
                return found[0]
            sums = self.asset(named('SHA256SUMS'), 128 * 1024).decode('utf-8')
            hashes = [line.split()[0] for line in sums.splitlines()
                      if len(line.split()) == 2 and line.split()[1].lstrip('*') == package['name']]
            if len(hashes) != 1:
                raise ReleaseError('Matrix release checksum does not identify the package.')
            record = self.validate(dict(
                package=package, signature=named(package['name'] + '.sig'),
                key=named('matrix-studio-release.asc'), sha256=hashes[0],
                source='github', requested_source=source,
                version=PACKAGE.fullmatch(package['name'])[1], fingerprint=FINGERPRINT,
                tag=data['tag_name'], checked_at=datetime.now(timezone.utc).isoformat()))
            if aur_record:
                comparison = self.run(['vercmp', aur_record['version'], record['version']],
                                      capture_output=True, text=True)
                if comparison.returncode or not re.fullmatch(r'-?\d+', comparison.stdout.strip()):
                    raise ReleaseError('Cannot compare the AUR and GitHub Matrix versions.')
                if int(comparison.stdout) >= 0:
                    record = aur_record
            self.save(record)
            return record
        except (ReleaseError, ValueError, KeyError, TypeError, AttributeError, IndexError, UnicodeError) as error:
            message = str(error) if isinstance(error, ReleaseError) else 'Invalid Matrix Studio release metadata.'
            self.save(dict(error=message, requested_source=source, checked_at=datetime.now(timezone.utc).isoformat()))
            raise ReleaseError(message) from None

    def status(self, source='auto'):
        """Cached metadata and read-only local package queries. No network."""
        release = self.cached(source)
        if release is None:
            return dict(state='UNKNOWN', label='Matrix Studio release',
                        detail='No release check yet. Select Check for updates.', release=None)
        try:
            installed = self.run(['pacman', '-Q', '--', 'fw16-ledmatrix'], capture_output=True,
                                 text=True, env=dict(os.environ, LC_ALL='C'))
            if installed.returncode == 1 and "package 'fw16-ledmatrix' was not found" in installed.stderr:
                version, newer = None, True
            elif installed.returncode == 0 and installed.stdout.split()[:1] == ['fw16-ledmatrix']:
                version = installed.stdout.split()[1]
                comparison = self.run(['vercmp', release['version'], version], capture_output=True, text=True)
                if comparison.returncode:
                    raise ValueError()
                newer = int(comparison.stdout.strip()) > 0
            else:
                raise ValueError()
        except (OSError, ValueError, IndexError):
            raise ReleaseError('Cannot compare installed Matrix Studio with the cached release.') from None
        return dict(state='DRIFT' if newer else 'OK', label='Matrix Studio version',
                    detail=f'Installed: {version or "not installed"}; available: {release["version"]}'
                           + f'; source: {release.get("source", "github")}; checked: {release["checked_at"]}',
                    installed=version, available=release['version'], release=release)

    def install(self, release, confirm):
        release = self.validate(release)
        current = self.run(['pacman', '-Q', '--', 'fw16-ledmatrix'], capture_output=True, text=True,
                           env=dict(os.environ, LC_ALL='C'))
        if current.returncode == 0:
            fields = current.stdout.split()
            if len(fields) != 2 or fields[0] != 'fw16-ledmatrix':
                raise ReleaseError('Cannot inspect the currently installed Matrix package.')
            compared = self.run(['vercmp', release['version'], fields[1]], capture_output=True, text=True)
            if compared.returncode or not re.fullmatch(r'-?\d+', compared.stdout.strip()):
                raise ReleaseError('Cannot compare Matrix package versions.')
            if int(compared.stdout) < 0:
                raise ReleaseError('Refusing to downgrade Matrix Studio to the cached release.')
        elif current.returncode != 1 or "package 'fw16-ledmatrix' was not found" not in current.stderr:
            raise ReleaseError('Cannot inspect the currently installed Matrix package.')
        if release.get('source') == 'aur':
            results = self.aur_fetch().get('results', [])
            if (len(results) != 1 or results[0].get('Name') != 'fw16-ledmatrix'
                    or results[0].get('Version') != release['version']
                    or results[0].get('Maintainer') != release['maintainer']
                    or results[0].get('URL', '').removesuffix('.git').rstrip('/') != f'https://github.com/{REPO}'):
                raise ReleaseError('Matrix AUR package changed since the check. Check for updates and review again.')
            if not confirm('Review and build fw16-ledmatrix from AUR using yay? '
                           'AUR build scripts are community-maintained code. Inspect the PKGBUILD/diffs when prompted.'):
                raise ReleaseError('AUR installation was not approved.')
            # No --noconfirm, blanket upgrades, dependency cleanup or retry fallback.
            if self.run(['yay', '-S', '--needed', '--', 'fw16-ledmatrix']).returncode:
                raise ReleaseError('Matrix AUR installation failed or was cancelled. Nothing was retried.')
            return
        if os.uname().machine != 'x86_64':
            raise ReleaseError('Matrix release packages support x86-64 only.')
        # Snapshot exact asset IDs from the reviewed plan. Do not resolve "latest" again.
        with tempfile.TemporaryDirectory(prefix='atelier-matrix-release-') as directory:
            directory = Path(directory)
            package = directory / release['package']['name']
            signature = directory / (package.name + '.sig')
            key = directory / 'matrix-studio-release.asc'
            package.write_bytes(self.asset(release['package'], 512 * 1024 * 1024))
            if hashlib.sha256(package.read_bytes()).hexdigest() != release['sha256']:
                raise ReleaseError('Matrix package checksum mismatch. Nothing was installed.')
            signature.write_bytes(self.asset(release['signature'], 128 * 1024))
            key.write_bytes(self.asset(release['key'], 128 * 1024))
            gnupg = directory / 'gnupg'
            gnupg.mkdir(mode=0o700)
            def gpg(*args):
                return self.run(['gpg', '--homedir', str(gnupg), '--batch', '--no-auto-key-retrieve',
                                 *args], capture_output=True, text=True, timeout=30)
            shown = gpg('--with-colons', '--import-options', 'show-only', '--import', str(key))
            primary = []
            pending = False
            for line in shown.stdout.splitlines():
                fields = line.split(':')
                if fields[0] == 'pub':
                    pending = True
                elif fields[0] == 'fpr' and pending:
                    primary.append(fields[9])
                    pending = False
            if shown.returncode or primary != [FINGERPRINT]:
                raise ReleaseError('Matrix signing key changed. Separate trust review is required.')
            if gpg('--import', str(key)).returncode:
                raise ReleaseError('Cannot load the pinned Matrix release key.')
            verified = gpg('--status-fd', '1', '--verify', str(signature), str(package))
            valid = [line.split() for line in verified.stdout.splitlines() if line.startswith('[GNUPG:] VALIDSIG ')]
            rejected = any(f'[GNUPG:] {code} ' in verified.stdout for code in
                           ('EXPKEYSIG', 'REVKEYSIG', 'KEYEXPIRED', 'SIGEXPIRED', 'EXPSIG', 'KEYREVOKED'))
            if verified.returncode or rejected or not any(
                    len(row) > 2 and (row[2] == FINGERPRINT or row[-1] == FINGERPRINT) for row in valid):
                raise ReleaseError('Matrix package signature verification failed. Nothing was installed.')
            query = self.run(['pacman', '-Qp', str(package)], capture_output=True, text=True)
            if query.returncode or query.stdout.split() != ['fw16-ledmatrix', release['version']]:
                raise ReleaseError('Matrix package identity/version differs from the reviewed release.')
            # Pacman has its own trust database. Never disable its signature policy.
            trust = self.run(['pacman-key', '--finger', FINGERPRINT], capture_output=True, text=True)
            if trust.returncode:
                if not confirm(f'Trust Matrix Studio release key {FINGERPRINT} in pacman?'):
                    raise ReleaseError('Signing-key trust was not approved. Nothing was installed.')
                for args in (['--add', str(key)], ['--lsign-key', FINGERPRINT]):
                    if self.run(['sudo', 'pacman-key', *args]).returncode:
                        raise ReleaseError('Pacman signing-key setup failed. Nothing was installed.')
            if self.run(['sudo', 'pacman', '-U', '--', str(package)]).returncode:
                raise ReleaseError('Matrix package installation failed or was cancelled. Nothing was retried.')
