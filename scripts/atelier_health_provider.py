#!/usr/bin/env python3
"""Atelier health provider adapter delegating read-only audit to desktop_setup.py."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
os.execv(sys.executable, [sys.executable, '-B', str(ROOT / 'scripts/desktop_setup.py'), *sys.argv[1:]])
