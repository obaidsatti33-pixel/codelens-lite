"""Shared test helpers."""

import tempfile
import textwrap
import unittest
from pathlib import Path


class TempRepoTestCase(unittest.TestCase):
    """Creates a temporary folder and lets tests write files into it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")
        return path
