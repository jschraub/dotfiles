"""Opt-in API validation against a disposable server, never the shared service."""
import os
import json
import base64
from contextlib import ExitStack
from pathlib import Path
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("ATELIER_API_TESTS") == "1",
                     "not tested: opt in with ATELIER_API_TESTS=1 (isolated OpenCode server)")
class LiveAIContractTest(unittest.TestCase):
    def test_controller_requests_pass_real_server_validation_without_inference(self):
        binary = shutil.which("opencode")
        self.assertIsNotNone(binary, "OpenCode 2.4.x is required for API tests")
        self.assertIsNotNone(shutil.which("node"), "Node is required for API tests")
        runtime = Path(os.environ.get("ATELIER_AI_CLIENT", str(
            Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
            / "atelier/ai-runtime/client.mjs"))).resolve()
        self.assertTrue(runtime.is_file(), "Install the pinned client with ./setup.sh ai")
        with tempfile.TemporaryDirectory(prefix="atelier-contract-") as directory, ExitStack() as cleanup:
            home = Path(directory)
            project = home / "project"
            project.mkdir()
            password = secrets.token_urlsafe(24)
            # Allowlist, not an inherited environment with cloud/provider credentials.
            env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "LD_LIBRARY_PATH")
                   if key in os.environ}
            env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                       XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"),
                       XDG_CACHE_HOME=str(home / "cache"), TMPDIR=str(home),
                       OPENCODE_DB=str(home / "contract.db"), OPENCODE_PASSWORD=password,
                       ATELIER_CONTRACT_KEY="FIXTURE_ONLY", NO_PROXY="127.0.0.1,localhost")
            config = home / "config/opencode"
            config.mkdir(parents=True)
            (config / "opencode.json").write_text(json.dumps({
                "$schema": "https://opencode.ai/config.json",
                "model": "atelier-contract/queued-only",
                "providers": {"atelier-contract": {
                    "env": ["ATELIER_CONTRACT_KEY"],
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"baseURL": "http://127.0.0.1:9/v1"},
                    "models": {"queued-only": {"name": "Queue-only contract fixture"}}
                }}
            }))
            server = subprocess.Popen(
                [binary, "serve", "--hostname", "127.0.0.1", "--port", "0"],
                cwd=project, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, start_new_session=True)
            cleanup.callback(server.stdout.close)
            lines = queue.Queue()

            def capture():
                for line in server.stdout:
                    lines.put(line)
            reader = threading.Thread(target=capture, daemon=True)
            reader.start()
            cleanup.callback(reader.join, timeout=2)
            cleanup.callback(self.stop_server, server)
            deadline = time.monotonic() + 30
            url = None
            while time.monotonic() < deadline:
                try:
                    line = lines.get(timeout=.2)
                except queue.Empty:
                    self.assertIsNone(server.poll(), "Isolated server exited before listening")
                    continue
                match = re.search(r"server listening on (http://127\.0\.0\.1:\d+)", line)
                if match:
                    url = match.group(1)
                    break
            self.assertIsNotNone(url, "Isolated server did not listen within 30s; logs withheld to protect credentials")
            env.update(ATELIER_OPENCODE_URL=url, ATELIER_AI_CLIENT=str(runtime),
                       ATELIER_TEST_HOME=str(home))
            result = subprocess.run(
                ["node", "--test", str(ROOT / "tests/ai_live_contract.test.mjs")],
                cwd=project, env=env, capture_output=True, text=True, timeout=40)
            encoded = base64.b64encode(("opencode:" + password).encode()).decode()
            output = (result.stdout + result.stderr).replace(password, "<REDACTED>").replace(encoded, "<REDACTED>")
            self.assertEqual(result.returncode, 0, output)
            self.assertIn("fail 0", output)
            self.stop_server(server)
            reader.join(timeout=2)
            server.stdout.close()

    @staticmethod
    def stop_server(server):
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
