"""Run the Node adapter tests without model calls, credentials or live sessions."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AICoreTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node required for optional AI bridge')
    def test_ai_adapter_contract_and_safety(self):
        result = subprocess.run(['node', '--test', str(ROOT / 'tests/ai_core.test.mjs')],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
