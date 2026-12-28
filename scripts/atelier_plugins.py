"""Install and inspect the opt-in Atelier plugin checkout without running plugins."""
import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


DEFAULT_REPO = 'https://github.com/jschraub/atelier-plugins.git'
WIDGETS = ('keep-awake', 'weather', 'codex-usage')


class PluginError(ValueError):
    pass


def qt6_formatter():
    # On Arch an unqualified /usr/bin/qmlformat can belong to Qt 5.
    native = '/usr/lib/qt6/bin/qmlformat'
    if os.access(native, os.X_OK):
        return native
    candidate = shutil.which('qmlformat6') or shutil.which('qmlformat')
    if candidate:
        version = subprocess.run([candidate, '--version'], capture_output=True, timeout=5)
        if version.returncode == 0 and (version.stdout + version.stderr).strip().startswith(b'qmlformat 6.'):
            return candidate
    return None


def atomic_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.plugins-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.write('\n')
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def codex_status():
    if not shutil.which('codex'):
        return 'DRIFT', 'Codex CLI is missing. Install it before using the quota widget.'
    try:
        result = subprocess.run(['codex', 'login', 'status'], capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=8, cwd='/')
    except (OSError, subprocess.TimeoutExpired):
        return 'UNKNOWN', 'Could not determine Codex login status.'
    if result.returncode == 0 and b'logged in using chatgpt' in (result.stdout + result.stderr).lower():
        return 'OK', 'Codex reports a ChatGPT login. Quota access was not requested.'
    return 'UNKNOWN', 'ChatGPT login not confirmed. Review codex login status locally.'


class PluginInstall:
    def __init__(self, home):
        config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
        data = Path(os.environ.get('XDG_DATA_HOME') or home / '.local/share')
        self.repo = data / 'atelier/plugins'
        self.marker = config / 'dotfiles/atelier-plugins.json'
        self.config = config / 'atelier/config.json'
        self.origin = os.environ.get('ATELIER_PLUGINS_REPO') or DEFAULT_REPO

    @property
    def managed(self):
        return self.marker.exists() or self.marker.is_symlink()

    def git(self, *args):
        try:
            result = subprocess.run(['git', '-C', self.repo, *args], capture_output=True, text=True,
                                    stdin=subprocess.DEVNULL, timeout=60, check=True,
                                    env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0'))
            return result.stdout if args[0] == 'cat-file' else result.stdout.strip()
        except (OSError, subprocess.SubprocessError, UnicodeError):
            raise PluginError('Cannot inspect or synchronize Atelier plugins. Check main and origin/main.') from None

    def revision(self, *, setup=False):
        if self.managed:
            try:
                valid = (not self.marker.is_symlink() and self.marker.is_file()
                         and json.loads(self.marker.read_text()) == self.marker_value())
            except ValueError:
                valid = False
            if not valid:
                raise PluginError('Plugin installation location changed. Review the managed checkout.')
        elif not setup:
            raise PluginError('Plugins are not managed. Run ./setup.sh plugins.')
        if (not self.repo.is_absolute() or self.repo.resolve() != self.repo
                or (self.repo / '.git').is_symlink() or not (self.repo / '.git').is_dir()
                or self.git('rev-parse', '--show-toplevel') != str(self.repo.resolve())):
            raise PluginError('Missing or foreign Atelier plugin checkout. Run ./setup.sh plugins.')
        allowed = {self.origin}
        if self.origin == DEFAULT_REPO:
            allowed.add('git@github.com:jschraub/atelier-plugins.git')
        if (self.git('remote', 'get-url', 'origin') not in allowed
                or self.git('symbolic-ref', '--short', 'HEAD') != 'main'
                or self.git('rev-parse', '--abbrev-ref', '@{upstream}') != 'origin/main'):
            raise PluginError('Plugins require the expected origin and main tracking origin/main.')
        if (self.git('status', '--porcelain') or self.git('ls-files', '--others')
                or any((self.repo / '.git' / name).exists() for name in
                       ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-apply', 'rebase-merge'))):
            raise PluginError('Atelier plugins have local changes or an unfinished Git operation.')
        return self.git('rev-parse', 'HEAD')

    def marker_value(self):
        return dict(version=1, checkout=str(self.repo))

    def remote(self):
        ahead, behind = map(int, self.git('rev-list', '--left-right', '--count', 'HEAD...origin/main').split())
        return dict(cached=True, revision=self.git('rev-parse', 'origin/main'), ahead=ahead, behind=behind)

    def target(self):
        current = self.revision(setup=True)
        remote = self.remote()
        if remote['ahead']:
            raise PluginError('Atelier plugins are ahead of or diverged from origin/main.')
        if current != remote['revision']:
            # A provider can run on the next timer tick. Check incoming entry
            # points before advancing the executable checkout.
            with tempfile.TemporaryDirectory() as tmp:
                tree = Path(tmp)
                for row in self.git('ls-tree', '-r', '-z', remote['revision'], '--', *WIDGETS).split('\0'):
                    if not row:
                        continue
                    metadata, name = row.split('\t', 1)
                    mode, _, oid = metadata.split()
                    path = tree / name
                    if mode not in ('100644', '100755') or '..' in path.parts or not path.is_relative_to(tree):
                        raise PluginError('Unsupported plugin tree entry.')
                    if len(Path(name).parts) == 2 and path.suffix in ('.json', '.py', '.qml'):
                        path.parent.mkdir(exist_ok=True)
                        path.write_text(self.git('cat-file', 'blob', oid))
                        path.chmod(int(mode, 8) & 0o777)
                self.validate_files(tree)
        return remote['revision']

    def settings(self):
        if self.config.is_symlink():
            raise PluginError('Refusing a symlinked Atelier configuration.')
        if not self.config.exists():
            return {'version': 1}
        try:
            config = json.loads(self.config.read_text())
            if not isinstance(config, dict) or config.get('version') != 1:
                raise ValueError()
            items = config.get('plugins', [])
            if not isinstance(items, list) or len(items) > 16:
                raise ValueError()
            seen = set()
            for item in items:
                name = item['id']
                delay = item.get('refreshSeconds', 300)
                slots = ('after-ai', 'before-system', 'energy' if name == 'keep-awake' else 'launcher-only')
                if (not isinstance(name, str) or name in seen or not isinstance(item.get('settings', {}), dict)
                        or type(delay) is not int or not 60 <= delay <= 86400
                        or item.get('slot', 'after-ai') not in slots):
                    raise ValueError()
                seen.add(name)
            return config
        except (ValueError, TypeError, KeyError):
            raise PluginError('Invalid Atelier configuration or plugin list. Review config.json locally.') from None

    def validate_files(self, tree=None):
        try:
            formatter = qt6_formatter()
        except (OSError, subprocess.SubprocessError):
            raise PluginError('Could not check the qmlformat version. Check Qt 6 tools.') from None
        for name in WIDGETS:
            folder = (tree or self.repo) / name
            try:
                if folder.is_symlink() or folder.stat().st_mode & 0o022:
                    raise ValueError()

                def file(filename):
                    path = folder / filename
                    if (Path(filename).name != filename or path.is_symlink() or not path.is_file()
                            or path.stat().st_mode & 0o022):
                        raise ValueError()
                    return path

                manifest = json.loads(file('plugin.json').read_text())
                if (manifest['id'] != name or manifest['version'] != 1
                        or not isinstance(manifest['name'], str) or not 1 <= len(manifest['name']) <= 40):
                    raise ValueError()
                if name == 'keep-awake':
                    if manifest['binding'] != 'idle-inhibitor' or not manifest['active'] or not manifest['inactive']:
                        raise ValueError()
                else:
                    provider = file(manifest['provider'])
                    panel = file(manifest['panel'])
                    if not os.access(provider, os.X_OK) or not panel.read_text().strip():
                        raise ValueError()
                    ast.parse(provider.read_text())
                    if formatter:
                        subprocess.run([formatter, str(panel)], check=True, timeout=5,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except subprocess.CalledProcessError as error:
                raise PluginError(f'Cannot validate {name}/Panel.qml: {formatter} exited {error.returncode}.') from None
            except subprocess.TimeoutExpired:
                raise PluginError(f'Cannot validate {name}/Panel.qml: {formatter} timed out.') from None
            except (OSError, ValueError, KeyError, TypeError, SyntaxError, subprocess.SubprocessError):
                raise PluginError(f'Missing or broken {name} plugin. Review its manifest and installed files.') from None

    def install(self, *, prompt=False):
        config = self.settings()
        if not self.repo.is_absolute() or self.repo.resolve() != self.repo:
            raise PluginError('Use a real, absolute XDG data path for plugins.')
        fresh = False
        if not self.repo.exists() and not self.repo.is_symlink():
            self.repo.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.repo.parent) as tmp:
                clone = Path(tmp) / 'plugins'
                subprocess.run(['git', 'clone', '--quiet', '--branch', 'main', '--', self.origin, clone],
                               check=True, capture_output=True, timeout=90)
                self.validate_files(clone)
                clone.rename(self.repo)
                fresh = True
        self.revision(setup=True)
        if not fresh:
            self.git('fetch', 'origin')
            self.git('merge', '--ff-only', self.target())
        self.validate_files()
        if 'plugins' not in config:
            weather = dict(latitude=None, longitude=None, unit='C')
            if prompt and sys.stdin.isatty():
                raw = input('Weather sends coordinates to Open-Meteo. Nearby town latitude,longitude (Enter to skip): ').strip()
                if raw:
                    try:
                        lat, lon = map(float, raw.split(','))
                        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                            raise ValueError()
                    except ValueError:
                        raise PluginError('Expected valid latitude,longitude. No settings changed.') from None
                    weather.update(latitude=lat, longitude=lon)
            config['plugins'] = [dict(id='keep-awake'), dict(id='weather', slot='before-system',
                                 refreshSeconds=900, settings=weather)]
            atomic_write(self.config, config)
        if not self.managed:
            atomic_write(self.marker, self.marker_value())

    def audit(self, report):
        try:
            self.revision()
            self.validate_files()
            remote = self.remote()
            if remote['ahead'] or remote['behind']:
                raise PluginError('Checkout differs from cached origin/main. Review ./update.sh --status.')
            config = self.settings()
            if 'plugins' not in config:
                raise PluginError('Missing plugin selection. Run ./setup.sh plugins.')
            report('OK', 'Atelier plugin checkout and manifests')
            for item in config['plugins']:
                if item['id'] == 'codex-usage':
                    found = shutil.which('codex')
                    report('OK' if found else 'UNKNOWN', 'Codex CLI',
                           'Check login separately with ./check-setup.sh plugins --check-codex.' if found
                           else 'CLI not found. Install Codex or disable the quota widget.')
                if item['id'] == 'weather':
                    values = item.get('settings', {})
                    coords = [values.get(k) for k in ('latitude', 'longitude')]
                    if coords == [None, None] and values.get('unit', 'C') in ('C', 'F'):
                        report('UNKNOWN', 'Weather location', 'No coordinates configured. Weather will stay offline.')
                    elif (any(type(v) not in (int, float) or not -limit <= v <= limit
                              for v, limit in zip(coords, (90, 180))) or values.get('unit', 'C') not in ('C', 'F')):
                        report('DRIFT', 'Weather settings', 'Check coordinates and unit in config.json.')
        except (PluginError, OSError) as error:
            report('DRIFT', 'Atelier plugins', str(error) if isinstance(error, PluginError) else 'Cannot inspect installation.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    installation = PluginInstall(Path.home())
    if args.dry_run:
        print(f'Would install plugins at {installation.repo}. Preserve existing selection or enable Keep Awake and Weather.')
    else:
        try:
            shell = Path.home() / '.config/quickshell/atelier'
            if not all((shell / name).is_file() for name in ('plugins.py', 'PluginPanel.qml', 'PluginsPanel.qml', 'plugin_preferences.py')):
                raise PluginError('Install the Atelier plugin host first: ./setup.sh quickshell plugins')
            installation.install(prompt=True)
            print('Plugins installed. Preferences apply on the next Atelier launch.')
        except PluginError as error:
            sys.exit(str(error))
        except (OSError, subprocess.SubprocessError, EOFError):
            sys.exit('Plugin installation stopped. Check the repository and configuration permissions.')
