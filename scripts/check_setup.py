"""Read-only comparison of installed configuration with this working checkout."""
import argparse
import importlib.util
import hashlib
import json
from collections import Counter
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import stat
import subprocess
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def registry(root):
    # setup.sh is safe to source; never call main, handlers, or installers.
    result = subprocess.run([
        'bash', '-c', 'source "$1"; for id in "${ORDER[@]}"; do '
        'printf "%s\\0%s\\0%s\\0%s\\0" "$id" "${PKGS[$id]:-}" "${STOW[$id]:-}" "${OPTIONAL[$id]:-0}"; done',
        'audit', str(root / 'setup.sh'),
    ], check=True, capture_output=True, text=True)
    fields = result.stdout.split('\0')[:-1]
    return {fields[i]: (fields[i + 1].split(), fields[i + 2].split(), fields[i + 3] == '1')
            for i in range(0, len(fields), 4)}


class Audit:
    def __init__(self, root=ROOT, home=None, machine=None, verbose=False):
        self.root = root
        self.home = Path.home() if home is None else home
        self.machine = machine
        self.verbose = verbose
        self.counts = Counter()

    def report(self, state, label, detail=''):
        self.counts[state] += 1
        if state != 'OK' or self.verbose:
            print(f'[{state}] {label}' + (f': {detail}' if detail else ''))

    def file(self, source, target, linked=False, mode=None, uid=None, gid=None):
        try:
            if not linked and target.is_symlink():
                self.report('DRIFT', str(target), 'installer expects a regular copy, not a symlink')
                return
            metadata = target.stat()
            if not stat.S_ISREG(metadata.st_mode):
                self.report('DRIFT', str(target), 'not a regular file')
            elif source.read_bytes() != target.read_bytes():
                label = source.relative_to(self.root) if source.is_relative_to(self.root) else source
                self.report('DRIFT', str(target), f'content differs from {label}')
            elif linked and source.resolve() != target.resolve():
                self.report('DRIFT', str(target), 'content matches, but not linked to this checkout')
            else:
                if mode is not None and metadata.st_mode & 0o7777 != mode:
                    self.report('DRIFT', str(target), f'expected permissions {mode:o}')
                elif uid is not None and metadata.st_uid != uid:
                    self.report('DRIFT', str(target), f'expected owner UID {uid}')
                elif gid is not None and metadata.st_gid != gid:
                    self.report('DRIFT', str(target), f'expected group GID {gid}')
                else:
                    self.report('OK', str(target))
        except FileNotFoundError as exc:
            if exc.filename == str(target):
                self.report('DRIFT', str(target), 'broken link' if target.is_symlink() else 'missing')
            else:
                self.report('UNKNOWN', str(target), 'source file unavailable')
        except (OSError, ValueError) as exc:
            self.report('UNKNOWN', str(target), f'cannot compare ({type(exc).__name__})')

    def stow(self, package):
        source = self.root / package
        if not source.is_dir():
            self.report('UNKNOWN', package, 'source package missing')
            return
        for file in sorted(source.rglob('*')):
            if '__pycache__' in file.relative_to(source).parts or file.suffix in ('.pyc', '.pyo'):
                continue
            if file.is_file():
                self.file(file, self.home / file.relative_to(source), linked=True)

    def packages(self, packages):
        if packages and not shutil.which('pacman'):
            self.report('UNKNOWN', 'packages', 'pacman unavailable')
            return
        for package in packages:
            if re.search(r'[<>=]', package):
                result = subprocess.run(['pacman', '-T', package], capture_output=True, text=True)
                if result.returncode == 0:
                    self.report('OK', f'package {package}')
                elif result.returncode == 127 and package in result.stdout.splitlines():
                    self.report('DRIFT', f'package {package}', 'missing or version too old')
                else:
                    self.report('UNKNOWN', f'package {package}', 'dependency query failed')
                continue
            result = subprocess.run(['pacman', '-Q', package], capture_output=True, text=True,
                                    env=dict(os.environ, LC_ALL='C'))
            if result.returncode == 0:
                self.report('OK', f'package {package}')
            elif result.returncode == 1 and f"package '{package}' was not found" in result.stderr:
                self.report('DRIFT', f'package {package}', 'not installed')
            else:
                self.report('UNKNOWN', f'package {package}', 'package query failed')

    def value(self, label, command, expected):
        if not shutil.which(command[0]):
            self.report('UNKNOWN', label, f'{command[0]} unavailable')
            return
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            self.report('UNKNOWN', label, 'query failed; no settings were changed')
        else:
            self.report('OK' if result.stdout.strip() == expected else 'DRIFT', label,
                        '' if result.stdout.strip() == expected else 'value differs from installer')

    def directory(self, target, mode, uid, gid):
        try:
            metadata = target.lstat()
            matches = (stat.S_ISDIR(metadata.st_mode) and metadata.st_mode & 0o7777 == mode
                       and metadata.st_uid == uid and metadata.st_gid == gid)
            self.report('OK' if matches else 'DRIFT', str(target),
                        '' if matches else f'expected directory owner {uid}:{gid}, permissions {mode:o}')
        except FileNotFoundError:
            self.report('DRIFT', str(target), 'missing directory')
        except OSError:
            self.report('UNKNOWN', str(target), 'cannot inspect directory')

    def tty(self):
        self.packages(['terminus-font', 'fish'])
        self.file(self.root / 'fish/.config/fish/tty.fish', self.home / '.config/fish/tty.fish', linked=True)
        self.file(self.root / 'fish/.config/fish/conf.d/00-atelier-palette.fish',
                  self.home / '.config/fish/conf.d/00-atelier-palette.fish', linked=True)
        try:
            text = Path('/etc/vconsole.conf').read_text()
            fonts = re.findall(r'^\s*FONT\s*=\s*["\']?([^\s"\']+)', text, re.MULTILINE)
            self.report('OK' if fonts == ['ter-v16n'] else 'DRIFT', 'console font', 'expected ter-v16n')
        except OSError as exc:
            self.report('DRIFT' if isinstance(exc, FileNotFoundError) else 'UNKNOWN',
                        '/etc/vconsole.conf', 'cannot read console font')
        try:
            text = (self.home / '.config/fish/config.fish').read_text()
            active = any(line.strip() in ['source ~/.config/fish/tty.fish',
                                         'test -f ~/.config/fish/tty.fish; and source ~/.config/fish/tty.fish']
                         for line in text.splitlines())
            self.report('OK' if active else 'DRIFT', 'TTY Fish config hook')
        except FileNotFoundError:
            self.report('DRIFT', 'TTY Fish config hook', 'config.fish missing')
        except OSError:
            self.report('UNKNOWN', 'TTY Fish config hook', 'cannot read config.fish')

    def greetd(self):
        self.packages(['greetd', 'greetd-regreet', 'hyprland', 'dbus', 'ttf-cascadia-code-nerd'])
        try:
            greeter = pwd.getpwnam('greeter')
        except KeyError:
            self.report('DRIFT', 'greeter user', 'missing')
            greeter = None
        self.directory(Path('/etc/greetd'), 0o755, 0, 0)
        if greeter:
            for path in ['/var/lib/regreet', '/var/log/regreet']:
                self.directory(Path(path), 0o750, greeter.pw_uid, greeter.pw_gid)
        for name in ['config.toml', 'hyprland.lua', 'regreet.toml', 'regreet.css']:
            self.file(self.root / 'greetd-setup/etc/greetd' / name, Path('/etc/greetd') / name,
                      mode=0o640 if name == 'config.toml' else 0o644,
                      uid=0, gid=0)
        self.file(self.root / 'greetd-setup/etc/pam.d/greetd-greeter', Path('/etc/pam.d/greetd-greeter'))
        self.file(self.root / 'backgrounds/.config/backgrounds/tolkien/balrog.jpg',
                  Path('/usr/share/backgrounds/greeter-tolkien.jpg'))
        self.file(self.root / 'greetd-setup/greeter-avatar.png', Path('/usr/share/backgrounds/greeter-avatar.png'))
        if shutil.which('systemctl'):
            result = subprocess.run(['systemctl', 'is-enabled', 'greetd'], capture_output=True, text=True)
            state = result.stdout.strip()
            if state in ['enabled', 'disabled', 'masked', 'not-found']:
                self.report('OK' if state == 'enabled' else 'DRIFT', 'greetd service', state)
            else:
                self.report('UNKNOWN', 'greetd service', 'cannot determine persistent enablement')
        else:
            self.report('UNKNOWN', 'greetd service', 'systemctl unavailable')

    def upall(self):
        self.file(self.root / 'upall-setup/usr/local/libexec/upall-pacman',
                  Path('/usr/local/libexec/upall-pacman'), mode=0o755, uid=0, gid=0)
        target = Path('/etc/sudoers.d/upall-pacman')
        expected = f'{pwd.getpwuid(os.getuid()).pw_name} ALL=(root) NOPASSWD: /usr/local/libexec/upall-pacman\n'
        try:
            same = not target.is_symlink() and target.read_text() == expected
            metadata = target.stat()
            same = same and metadata.st_uid == 0 and metadata.st_gid == 0 and metadata.st_mode & 0o7777 == 0o440
            self.report('OK' if same else 'DRIFT', str(target), '' if same else 'policy/owner/permissions differ')
        except FileNotFoundError:
            self.report('DRIFT', str(target), 'missing')
        except OSError:
            self.report('UNKNOWN', str(target), 'not readable; inspect as administrator (audit never runs sudo)')

    def thunar(self):
        self.packages(['thunar', 'thunar-archive-plugin', 'tumbler', 'xarchiver', 'polkit',
                       'gvfs', 'gvfs-mtp', 'gvfs-smb', 'python', 'inter-font', 'breeze-icons'])
        self.stow('desktop-theme')
        for key, (_, expected) in json.loads((self.root / 'thunar/preferences.json').read_text()).items():
            self.value(f'Thunar {key}', ['xfconf-query', '-c', 'thunar', '-p', '/' + key], expected)
        self.value('Default file manager', ['xdg-mime', 'query', 'default', 'inode/directory'], 'thunar.desktop')
        config = Path(os.environ.get('XDG_CONFIG_HOME') or self.home / '.config')
        try:
            current = ET.parse(config / 'Thunar/uca.xml').getroot()
            desired = ET.parse(self.root / 'thunar/uca.xml').getroot()
            for action in desired:
                identifier = action.findtext('unique-id')
                matches = [a for a in current if a.findtext('unique-id') == identifier]
                expected = {c.tag: c.text or '' for c in action}
                if identifier == 'atelier-zed' and not shutil.which('zeditor'):
                    expected['command'] = 'zed %F'
                same = len(matches) == 1 and {c.tag: c.text or '' for c in matches[0]} == expected
                self.report('OK' if same else 'DRIFT', f'Thunar action {identifier}')
        except (OSError, ET.ParseError):
            self.report('DRIFT', 'Thunar custom actions', 'missing or invalid XML')

    def atelier_dir(self):
        return Path(os.environ.get('ATELIER_DIR') or self.home / 'code/atelier')

    def quickshell(self):
        self.stow('hyprland-common')
        atelier = self.atelier_dir()
        checker = atelier / 'install.sh'
        if not checker.is_file():
            self.report('DRIFT', 'Atelier standalone checkout',
                        f'missing {atelier}; run ./setup.sh quickshell or ./install-atelier.sh')
        else:
            env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / '.config'))
            result = subprocess.run([str(checker), '--check'], capture_output=True, text=True, env=env)
            self.report('OK' if result.returncode == 0 else 'DRIFT', 'Atelier standalone links',
                        '' if result.returncode == 0 else 'run ./install-atelier.sh to sync or migrate links')
        cfg = self.home / '.config/atelier/config.json'
        try:
            data = json.loads(cfg.read_text())
            providers = data.get('providers', {}) if isinstance(data, dict) else {}
            expected_updates = str((self.root / 'scripts/atelier_update_provider.py').resolve())
            expected_health = str((self.root / 'scripts/atelier_health_provider.py').resolve())
            ok = (data.get('version') == 1
                  and providers.get('updates') == expected_updates
                  and providers.get('health') == expected_health)
            self.report('OK' if ok else 'DRIFT', str(cfg), '' if ok else 'run ./install-atelier.sh to update provider paths')
        except (OSError, ValueError):
            self.report('DRIFT', str(cfg), 'missing or invalid Atelier config; run ./install-atelier.sh')

    def ai(self):
        atelier = self.atelier_dir()
        ai_source = atelier / 'ai'
        if not (ai_source / 'package.json').is_file():
            self.report('UNKNOWN', 'Atelier OpenCode client runtime',
                        f'missing {ai_source}; run ./install-atelier.sh --ensure-checkout')
            return
        data = Path(os.environ.get('XDG_DATA_HOME') or self.home / '.local/share')
        runtime = data / 'atelier/ai-runtime'
        for name in ('package.json', 'package-lock.json', 'client.mjs'):
            self.file(ai_source / name, runtime / name)
        expected = json.loads((ai_source / 'package.json').read_text())['dependencies']['@opencode/client']
        try:
            installed = json.loads((runtime / 'node_modules/@opencode/client/package.json').read_text())['version']
        except (OSError, ValueError, KeyError):
            installed = ''
        self.report('OK' if installed == expected else 'DRIFT', 'Atelier OpenCode client runtime',
                    '' if installed == expected else 'run ./setup.sh ai; no credentials are installed')

    def theme(self):
        result = subprocess.run(['python3', str(self.root / 'scripts/render_theme.py'), '--check'],
                                capture_output=True, text=True)
        self.report('OK' if result.returncode == 0 else 'DRIFT', 'generated theme palettes',
                    '' if result.returncode == 0 else 'run python3 scripts/render_theme.py')
        for key, expected in [('gtk-theme', "'Atelier'"), ('color-scheme', "'prefer-dark'"),
                              ('font-name', "'Inter 10'"), ('cursor-theme', "'Bibata-Modern-Amber'"),
                              ('cursor-size', '24')]:
            self.value(f'org.gnome.desktop.interface {key}',
                       ['gsettings', 'get', 'org.gnome.desktop.interface', key], expected)
        data = Path(os.environ.get('XDG_DATA_HOME') or self.home / '.local/share')
        pointer = data / 'icons/Bibata-Modern-Amber/cursors/left_ptr'
        self.report('OK' if pointer.is_file() else 'DRIFT', 'Bibata Modern Amber cursor assets',
                    '' if pointer.is_file() else 'run python3 scripts/install_cursor.py')
        if shutil.which('gsettings'):
            keys = subprocess.run(['gsettings', 'list-keys', 'org.gnome.desktop.interface'],
                                  capture_output=True, text=True).stdout.splitlines()
            if 'accent-color' in keys:
                self.value('GTK accent', ['gsettings', 'get', 'org.gnome.desktop.interface', 'accent-color'], "'yellow'")
        # Read JSONC without printing local settings; preserve all unrelated values.
        spec = importlib.util.spec_from_file_location('apply_theme', self.root / 'scripts/apply_theme.py')
        theme = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(theme)
        for path, key, expected in [
            (self.home / '.config/opencode/cli.json', 'theme', {'name': 'system', 'mode': 'dark'}),
            (self.home / '.config/Code/User/settings.json', 'workbench.colorTheme', 'Atelier Amber'),
            (self.home / '.config/zed/settings.json', 'theme', theme.ZED_THEME),
        ]:
            if not path.parent.exists():
                continue
            try:
                data = theme.parse_jsonc(path.read_text())
                self.report('OK' if data.get(key) == expected else 'DRIFT', f'{path}: {key}')
            except (OSError, ValueError):
                self.report('DRIFT', str(path), 'missing or invalid settings')
        for profile in theme.browser_profiles(self.home, self.home / '.config'):
            self.file(self.root / 'desktop-theme/.local/share/atelier/browser.css',
                      profile / 'chrome/atelier.css', linked=True)
            for relative, pattern in [
                ('chrome/userChrome.css', r'@import url\("atelier\.css"\);'),
                ('user.js', r'(?m)^[ \t]*user_pref\("toolkit\.legacyUserProfileCustomizations\.stylesheets",[ \t]*true\);'),
            ]:
                path = profile / relative
                try:
                    self.report('OK' if re.search(pattern, path.read_text()) else 'DRIFT', f'{path}: Atelier hook')
                except OSError:
                    self.report('DRIFT', str(path), 'missing or unreadable appearance hook')
        self.file(self.root / 'atelier-theme/.config/atelier/theme.json',
                  self.home / '.config/atelier/theme.json', linked=True)
        for package, relative in [
            ('ghostty', '.config/ghostty/themes/Atelier Amber'),
            ('ghostty', '.config/ghostty/atelier.css'),
            ('zed', '.config/zed/themes/atelier-amber.json'),
            ('fish', '.config/fish/conf.d/00-atelier-palette.fish'),
            ('claude', '.claude/atelier-palette.sh'),
        ]:
            rel = Path(relative)
            app_directory = self.home / rel.parts[0]
            if rel.parts[0] == '.config':
                app_directory /= rel.parts[1]
            if app_directory.exists():
                self.file(self.root / package / relative, self.home / relative, linked=True)
        self.report('UNKNOWN', 'runtime appearance', 'GTK/browser/editor reload and other-machine visuals require a visual check')

    def zed(self):
        spec = importlib.util.spec_from_file_location('apply_theme_for_zed_audit', self.root / 'scripts/apply_theme.py')
        theme = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(theme)
        path = self.home / '.config/zed/settings.json'
        try:
            data = theme.parse_jsonc(path.read_text())
            self.report('OK' if data.get('theme') == theme.ZED_THEME else 'DRIFT', f'{path}: theme')
        except (OSError, ValueError):
            self.report('DRIFT', str(path), 'missing or invalid Zed settings')
        self.value('default text editor', ['xdg-mime', 'query', 'default', 'text/plain'], 'atelier-editor.desktop')

    def casting(self):
        sharing = self.atelier_dir() / 'shell/.config/quickshell/atelier/sharing.py'
        if not sharing.is_file():
            self.report('UNKNOWN', 'casting diagnostics', f'Atelier checkout missing ({sharing}); run ./install-atelier.sh')
        else:
            try:
                result = subprocess.run(['python3', '-B', str(sharing), '--check'],
                                        capture_output=True, text=True, timeout=50, check=True)
                data = json.loads(result.stdout)
                for key in ('airplay', 'airplayCompatible', 'network'):
                    self.report('OK' if data.get(key) else 'DRIFT', 'sharing backend ' + key,
                                data.get('airplayIssue', '') if key == 'airplayCompatible' and not data.get(key) else '')
                for key in ('pipewiresrc', 'pulsesrc', 'x264enc'):
                    self.report('OK' if data.get('plugins', {}).get(key) else 'DRIFT', 'sharing GStreamer ' + key)
            except (OSError, ValueError, subprocess.SubprocessError):
                self.report('UNKNOWN', 'casting diagnostics', 'unable to query backends/plugins')
        self.report('UNKNOWN', 'casting runtime', 'test the real TV, GPU encoder, portal, pairing, audio and Stop on each machine')

    def external(self, item):
        # Installers follow moving upstream branches, not a committed version.
        locations = {
            'matrix': ('MATRIX_DIR', self.home / 'code/matrix', ['install.sh']),
            'cloudflare-skills': ('CLOUDFLARE_SKILLS_DIR', self.home / '.config/opencode/skills/cloudflare-skills', ['skills']),
            'mattpocock-skills': ('MATTPOCOCK_SKILLS_DIR', self.home / '.config/opencode/skills/mattpocock-skills',
                                 ['skills/productivity', 'skills/engineering']),
        }
        variable, default, paths = locations[item]
        checkout = Path(os.environ.get(variable) or default)
        for name in ['.git'] + paths:
            target = checkout / name
            try:
                metadata = target.stat()
                matches = (stat.S_ISREG(metadata.st_mode) and os.access(target, os.X_OK)
                           if name == 'install.sh' else stat.S_ISDIR(metadata.st_mode))
                self.report('OK' if matches else 'DRIFT', str(target), '' if matches else 'wrong type or permissions')
            except FileNotFoundError:
                self.report('DRIFT', str(target), 'missing')
            except OSError:
                self.report('UNKNOWN', str(target), 'cannot inspect checkout')
        self.report('UNKNOWN', item, 'upstream version and delegated installation are not pinned/audited; no network access')

    def keyring(self):
        selector = self.home / '.config/dotfiles/keyring'
        if not selector.is_file() or selector.read_text().strip() != 'oo7':
            self.report('UNKNOWN', 'keyring runtime', 'tooling installed; run scripts/setup-oo7.sh locally to provision oo7')
            return
        config = self.home / '.config'
        data = Path(os.environ.get('XDG_DATA_HOME') or self.home / '.local/share')
        templates = self.root / 'keyring/.local/share/atelier-keyring'
        for name, target in {
            'org.freedesktop.secrets.service': data / 'dbus-1/services/org.freedesktop.secrets.service',
            'oo7-credentials.conf': config / 'systemd/user/oo7-daemon.service.d/20-atelier-credentials.conf',
            'gnome-keyring-secrets.desktop': config / 'autostart/gnome-keyring-secrets.desktop',
            'gnome-keyring-pkcs11.desktop': config / 'autostart/gnome-keyring-pkcs11.desktop',
            'gnome-keyring.module': config / 'pkcs11/modules/gnome-keyring.module',
        }.items():
            self.file(templates / name, target, mode=0o600)
        for unit in ('gnome-keyring-daemon.service', 'gnome-keyring-daemon.socket'):
            self.file(templates / 'masked-unit', config / 'systemd/user' / unit, mode=0o600)
        if (config / 'systemd/user/gnome-keyring-daemon.service.d/20-atelier-pkcs11.conf').exists():
            self.report('DRIFT', 'legacy GNOME PKCS#11 drop-in', 'run desktop-keyring refresh to retire the old configuration')
        credential = config / 'credstore.encrypted/oo7.keyring-encryption-password'
        try:
            metadata = credential.stat()
            valid = (not credential.is_symlink() and stat.S_ISREG(metadata.st_mode)
                     and metadata.st_mode & 0o7777 == 0o600 and metadata.st_uid == os.getuid())
            self.report('OK' if valid else 'DRIFT', str(credential), '' if valid else 'requires owned regular file, mode 600')
        except FileNotFoundError:
            self.report('DRIFT', str(credential), 'provision locally; never sync the credential')
        self.report('UNKNOWN', 'keyring runtime', 'run desktop-keyring status and test fresh login/resume; audit never reads secrets')

    def access(self):
        for directory in ('/etc/atelier', '/etc/atelier/access', '/usr/share/atelier', '/usr/share/atelier/access', '/usr/share/atelier/access/avatars'):
            path = Path(directory)
            try:
                metadata = path.stat()
                matches = not path.is_symlink() and metadata.st_uid == metadata.st_gid == 0 and metadata.st_mode & 0o7777 == 0o755
                self.report('OK' if matches else 'DRIFT', directory, '' if matches else 'requires root:root 755')
            except FileNotFoundError:
                self.report('DRIFT', directory, 'not staged')
        atelier = self.atelier_dir()
        source = atelier / 'shell/.config/quickshell/atelier'
        auth_setup = atelier / 'access/auth-setup'
        if not (auth_setup / 'qmldir').is_file():
            self.report('UNKNOWN', 'Atelier access sources', f'missing {atelier}; run ./install-atelier.sh --ensure-checkout')
        else:
            names = {line.split()[-1] for line in (auth_setup / 'qmldir').read_text().splitlines() if line.strip()}
            names |= {'lock.qml', 'greeter.qml', 'atelier_config.py', 'access_identity.py',
                      'fingerprint_monitor.py', 'fingerprint_state.py', 'fingerprint_environment.py',
                      'greetd_transport.py', 'greetd_protocol.py'}
            for name in sorted(names):
                self.file(source / name, Path('/etc/atelier/access') / name, mode=0o644, uid=0, gid=0)
            self.file(auth_setup / 'qmldir', Path('/etc/atelier/access/qmldir'), mode=0o644, uid=0, gid=0)
            for name in ('atelier-lock', 'atelier-fingerprint', 'atelier-login'):
                self.file(auth_setup / 'pam' / name, Path('/etc/pam.d') / name, mode=0o644, uid=0, gid=0)
            self.file(auth_setup / 'pam-method/pam_atelier_method.c', Path('/etc/atelier/access/pam_atelier_method.c'), mode=0o644, uid=0, gid=0)
            self.file(atelier / 'access/build_auth_method.py', Path('/etc/atelier/access/auth_method_build.py'), mode=0o644, uid=0, gid=0)
            pam = Path('/etc/pam.d/greetd')
            if pam.is_file() and any(line.split() == ['auth', 'substack', 'atelier-login'] for line in pam.read_text().splitlines()):
                self.file(auth_setup / 'pam/greetd', pam, mode=0o644, uid=0, gid=0)
                module = Path('/usr/lib/security/pam_atelier_method.so')
                stamp = Path('/etc/atelier/access/pam-method.sha256')
                try:
                    metadata = module.stat()
                    matches = (not module.is_symlink() and not stamp.is_symlink() and metadata.st_uid == 0
                               and metadata.st_mode & 0o7777 == 0o644
                               and hashlib.sha256(module.read_bytes()).hexdigest() == stamp.read_text().strip())
                    self.report('OK' if matches else 'DRIFT', str(module), '' if matches else 'restage the selector module')
                except FileNotFoundError:
                    self.report('DRIFT', str(module), 'restage the selector module')
        self.file(self.root / 'atelier-theme/.config/atelier/theme.json',
                  Path('/etc/atelier/access/theme.json'), mode=0o644, uid=0, gid=0)
        self.file(self.root / 'backgrounds/.config/backgrounds/tolkien/balrog.jpg',
                  Path('/usr/share/atelier/access/background.jpg'), mode=0o644, uid=0, gid=0)
        self.file(self.root / 'greetd-setup/greeter-avatar.png',
                  Path('/usr/share/atelier/access/avatars') / f'{os.getuid()}.png', mode=0o644, uid=0, gid=0)
        self.report('UNKNOWN', 'authentication runtime', 'test real password/fingerprint, output coverage, resume and a fresh login; audit never authenticates')

    def item(self, item, entries):
        print(f'\n== {item} ==')
        packages, stow, _ = entries.get(item, ([], [], False))
        if item == 'greetd' and Path('/etc/atelier/access/greeter-selected').is_file():
            packages = [package for package in packages if package != 'greetd-regreet']
        if item == 'hyprland':
            config = Path(os.environ.get('XDG_CONFIG_HOME') or self.home / '.config')
            selector = config / 'dotfiles/lock-screen'
            if selector.is_file() and selector.read_text().strip() == 'atelier':
                packages = [package for package in packages if package != 'hyprlock']
            keyring = config / 'dotfiles/keyring'
            if keyring.is_file() and keyring.read_text().strip() == 'oo7':
                packages = [package for package in packages if package != 'gnome-keyring']
        self.packages(packages)
        for package in stow:
            self.stow(package)
        if item == 'hyprland':
            self.stow('editor')
            self.stow('hyprland-common')
            if self.machine:
                self.stow(f'hyprland-{self.machine}')
            else:
                self.report('UNKNOWN', 'Hyprland profile', 'use --machine mini-mecha or --machine oki-mecha')
        elif item == 'quickshell':
            self.quickshell()
        elif item == 'plugins':
            from atelier_plugins import PluginInstall
            PluginInstall(self.home).audit(self.report)
            for name in ('plugins.py', 'PluginPanel.qml', 'PluginsPanel.qml', 'plugin_preferences.py'):
                relative = Path('.config/quickshell/atelier') / name
                self.file(self.atelier_dir() / 'shell' / relative, self.home / relative, linked=True)
        elif item == 'greetd' and Path('/etc/atelier/access/greeter-selected').is_file():
            self.access()
        elif item in ['tty', 'greetd', 'upall', 'thunar', 'ai', 'theme', 'zed', 'access', 'casting', 'keyring']:
            getattr(self, item)()
        elif item == 'pam':
            self.file(self.root / 'pam-setup/etc/pam.d/hyprlock', Path('/etc/pam.d/hyprlock'), mode=0o644, uid=0, gid=0)
        elif item in ['matrix', 'cloudflare-skills', 'mattpocock-skills']:
            self.external(item)
        elif item == 'fish':
            for name in ['fisher', 'tide']:
                file = self.home / '.config/fish/functions' / f'{name}.fish'
                self.report('OK' if file.is_file() else 'DRIFT', f'Fish plugin {name}')
            self.report('UNKNOWN', 'Fish plugins', 'presence checked; upstream versions and runtime behavior not audited')


def main():
    entries = registry(ROOT)
    choices = list(entries) + ['pam', 'upall']
    parser = argparse.ArgumentParser(description='Read-only audit against the current checkout; no repairs, sudo, or network.')
    parser.add_argument('items', nargs='*', help='setup item names, pam, or upall; default: all')
    parser.add_argument('--list', action='store_true', help='list supported items')
    parser.add_argument('--verbose', action='store_true', help='also print matching checks')
    parser.add_argument('--check-codex', action='store_true', help='explicitly run codex login status, suppressing all raw output')
    parser.add_argument('--machine', choices=['mini-mecha', 'oki-mecha'], default=os.environ.get('HYPR_MACHINE'))
    args = parser.parse_args()
    if args.list:
        print(' '.join(choices))
        return 0
    defaults = [item for item in choices if not entries.get(item, ([], [], False))[2]]
    items = args.items or defaults
    if items == ['all']:
        items = defaults
    if items is defaults and (Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
                              / 'dotfiles/atelier-plugins.json').is_file():
        items.append('plugins')
    if any(item not in choices for item in items):
        parser.error('unknown item; use --list')
    machine = args.machine
    if machine and machine not in ['mini-mecha', 'oki-mecha']:
        parser.error('invalid HYPR_MACHINE; use mini-mecha or oki-mecha')
    if not machine:
        machine = next((name for name in ['mini-mecha', 'oki-mecha'] if name in socket.gethostname()), None)
    audit = Audit(machine=machine, verbose=args.verbose)
    print(f'Baseline: current working checkout at {ROOT}')
    print('Only selected expectations are checked; no extra files are deleted or reported as drift.')
    if not args.items or args.items == ['all']:
        print('[SKIP] Matrix hardware and staged access-screen migration are opt-in; audit explicitly when used.')
    audit.packages(['stow'])
    for item in dict.fromkeys(items):
        audit.item(item, entries)
    if args.check_codex:
        from atelier_plugins import codex_status
        state, detail = codex_status()
        audit.report(state, 'Codex ChatGPT login', detail)
        if state == 'OK' and not args.verbose:
            print('[OK] ' + detail)
    print('\nSummary: ' + ', '.join(f'{audit.counts[state]} {state}' for state in ['OK', 'DRIFT', 'UNKNOWN']))
    return 1 if audit.counts['DRIFT'] else 2 if audit.counts['UNKNOWN'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
