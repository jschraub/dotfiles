#!/usr/bin/env python3
"""On-demand, RAM-only home filename index. Never reads file contents."""
from collections import deque
import heapq
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

MAX_ENTRIES = 250_000
MAX_SECONDS = 45
MAX_RESULTS = 60


def directory_fd(home, relative):
    """Open beneath home without following any queued directory symlink."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(home, flags)
    try:
        for part in relative.parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def fuzzy_score(query, path):
    """Ordered subsequence matching, with basename/contiguous/boundary bonuses."""
    query = query.casefold().strip()
    if not query:
        return None
    text = path.casefold()
    score = 0
    for word in query.split():
        pos, previous = 0, -2
        for char in word:
            found = text.find(char, pos)
            if found < 0:
                return None
            score += 8 if found == previous + 1 else 0
            score += 6 if found == 0 or text[found - 1] in "/_-. " else 0
            score -= min(found - pos, 20)
            previous, pos = found, found + 1
        if word in Path(text).name:
            score += 60
        if word in text:
            score += 30
    return score - len(path) / 1000


def checked_path(home, value, hidden=False):
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("Invalid file selection.")
    home = home.resolve()
    path = Path(value)
    try:
        relative = path.relative_to(home)
        resolved = path.resolve(strict=True)
        real_relative = resolved.relative_to(home)
    except (ValueError, OSError, RuntimeError):
        raise ValueError("The file is missing or outside your home directory.") from None
    if ".." in relative.parts or (not hidden and any(p.startswith(".") for p in (*relative.parts, *real_relative.parts))):
        raise ValueError("Enable hidden search to use this file.")
    # Do not open devices, sockets, FIFOs or execute selected programs.
    if not (resolved.is_file() or resolved.is_dir()):
        raise ValueError("Only regular files and folders can be opened.")
    return path


def file_action(home, request):
    path = checked_path(home, request.get("path"), request.get("hidden") is True)
    choice = request.get("choice", "open")
    if choice == "copy":
        subprocess.run(["wl-copy"], input=str(path), text=True, check=True, timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif choice == "reveal":
        from gi.repository import Gio, GLib
        # Thunar implements FileManager1; it has no --select CLI flag.
        proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES | Gio.DBusProxyFlags.DO_NOT_CONNECT_SIGNALS,
            None, "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
            "org.freedesktop.FileManager1", None)
        proxy.call_sync("ShowItems", GLib.Variant("(ass)", ([path.as_uri()], "")),
                        Gio.DBusCallFlags.NONE, 5000, None)
    elif choice == "zed":
        editor = shutil.which("zeditor") or shutil.which("zed")
        if not editor:
            raise ValueError("Zed is not installed.")
        subprocess.Popen([editor, "--", str(path)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    elif choice == "open":
        from gi.repository import Gio
        if path.suffix == ".desktop" or (path.is_file() and path.stat().st_mode & stat.S_IXUSR):
            raise ValueError("Executable files are not run from file search. Use Open in Zed or reveal in Thunar.")
        app = Gio.AppInfo.get_default_for_type(
            Gio.content_type_guess(str(path), None)[0] if path.is_file() else "inode/directory", False)
        if app is None:
            raise ValueError("No default application. Reveal in Thunar or choose Open in Zed.")
        # Native launch in this isolated worker, not the desktop's protocol pipe.
        with open(os.devnull, "r+b") as null:
            from gi.repository import GLib
            if not hasattr(app, "launch_uris_as_manager_with_fds"):
                raise ValueError("Default application cannot be opened safely. Reveal in Thunar.")
            if not app.launch_uris_as_manager_with_fds(
                    [path.as_uri()], None, GLib.SpawnFlags.SEARCH_PATH, None, None, None, None,
                    null.fileno(), null.fileno(), null.fileno()):
                raise ValueError("Default application could not be launched.")
    else:
        raise ValueError("Choose an available file action.")


class HomeIndex:
    def __init__(self, home, emit, max_entries=MAX_ENTRIES, max_seconds=MAX_SECONDS):
        self.home, self.emit = home.resolve(), emit
        self.max_entries, self.max_seconds = max_entries, max_seconds
        self.entries = []
        self.hidden = False
        self.active = False
        self.scanning = False
        self.complete = False
        self.limited = False
        self.started = 0
        self.scan_version = 0
        self.query_version = 0
        self.request = {}
        self.lock = threading.RLock()
        self.searches = ThreadPoolExecutor(max_workers=1)

    def hide(self):
        with self.lock:
            self.active = False
            self.query_version += 1
            self.scan_version += 1
            self.scanning = False
            self.request = {}
            if self.hidden:
                self.entries = []
                self.complete = False
                self.hidden = False

    def query(self, request):
        query = request.get("query", "")
        if not isinstance(query, str) or len(query) > 256:
            raise ValueError("File search is limited to 256 characters.")
        hidden = request.get("hidden") is True
        with self.lock:
            self.active = True
            self.query_version += 1
            self.request = dict(request)
            if hidden != self.hidden or request.get("refresh") is True or (self.complete and time.monotonic() - self.started > 60):
                self.scan_version += 1
                self.entries = []
                self.complete = False
                self.scanning = False
            self.hidden = hidden
            if query.strip() and not self.scanning and not self.complete:
                self.scan_version += 1
                self.scanning = True
                self.entries = []
                self.limited = False
                self.started = time.monotonic()
                threading.Thread(target=self.scan, args=(self.scan_version, hidden), daemon=True).start()
            self.publish()

    def scan(self, version, hidden):
        queue, batch = deque([Path(".")]), []
        last = time.monotonic()
        limited = False
        while queue:
            with self.lock:
                if version != self.scan_version or not self.active:
                    return
                if len(self.entries) >= self.max_entries or time.monotonic() - self.started > self.max_seconds:
                    limited = True
                    break
            try:
                parent = queue.popleft()
                fd = directory_fd(self.home, parent)
                try:
                    with os.scandir(fd) as items:
                        for i, entry in enumerate(items):
                            if i % 256 == 0 and version != self.scan_version:
                                return
                            if not hidden and entry.name.startswith("."):
                                continue
                            relative = str(parent / entry.name)
                            if len(relative) > 4096:
                                continue
                            directory = entry.is_dir(follow_symlinks=False)
                            if directory:
                                queue.append(Path(relative))
                            if directory or entry.is_file(follow_symlinks=False) or entry.is_symlink():
                                batch.append((relative, directory))
                            if len(self.entries) + len(batch) >= self.max_entries or time.monotonic() - self.started > self.max_seconds:
                                limited = True
                                break
                finally:
                    os.close(fd)
            except OSError:
                continue
            with self.lock:
                if version != self.scan_version:
                    return
                self.entries.extend(batch)
                batch = []
                if time.monotonic() - last > .5:
                    self.publish()
                    last = time.monotonic()
            if limited:
                break
        with self.lock:
            if version != self.scan_version:
                return
            self.limited, self.complete, self.scanning = limited, True, False
            self.publish()

    def publish(self):
        self.searches.submit(self.results, self.query_version)

    def results(self, version):
        with self.lock:
            if version != self.query_version or not self.active:
                return
            request = dict(self.request)
            entries = list(self.entries)
        query = request.get("query", "")
        matches = []
        for i, (relative, directory) in enumerate(entries if query.strip() else []):
            if i % 256 == 0 and version != self.query_version:
                return
            score = fuzzy_score(query, relative)
            if score is not None:
                matches.append((score, relative, directory))
        top = heapq.nsmallest(MAX_RESULTS, matches, key=lambda r: (-r[0], len(r[1]), r[1]))
        rows = [{"kind": "file", "path": str(self.home / rel), "hidden": request.get("hidden") is True,
                 "name": Path(rel).name, "description": "~" if Path(rel).parent == Path(".") else "~/" + str(Path(rel).parent),
                 "icon": "folder" if directory else "text-x-generic"} for _, rel, directory in top]
        with self.lock:
            if version == self.query_version and self.active:
                self.emit("files", {"requestId": request.get("requestId"), "rows": rows,
                          "scanning": self.scanning, "limited": self.limited, "count": len(self.entries)})


def main():
    output_lock = threading.Lock()
    def emit(kind, data):
        with output_lock:
            print(json.dumps({"type": kind, "data": data}), flush=True)
    index = HomeIndex(Path.home(), emit)
    try:
        for line in sys.stdin:
            request = {}
            try:
                if len(line) > 16384:
                    raise ValueError("File request is too large.")
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("Invalid file request.")
                if request.get("action") == "query":
                    index.query(request)
                elif request.get("action") == "hide":
                    index.hide()
                elif request.get("action") == "file":
                    if not index.active or request.get("requestId") != index.request.get("requestId"):
                        raise ValueError("File selection is stale. Search again.")
                    if (request.get("hidden") is True) != index.hidden:
                        raise ValueError("File search scope changed. Select the file again.")
                    file_action(index.home, request)
                    emit("file-result", {"ok": True, "requestId": request.get("requestId")})
                else:
                    raise ValueError("Unknown file action.")
            except Exception as error:
                emit("file-result", {"ok": False, "requestId": request.get("requestId") if isinstance(request, dict) else None,
                                    "message": str(error) if isinstance(error, ValueError) else "File action failed. Search again or use Thunar."})
    finally:
        index.hide()
        index.searches.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
