import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import main as launcher


class FrontendBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'src').mkdir()
        (self.root / 'src/main.js').write_text('initial source', encoding='utf-8')
        self.patch = patch.object(launcher, 'FRONTEND', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def build(self):
        def run(command, **kwargs):
            if command[-1] == 'build':
                (self.root / 'dist/assets').mkdir(parents=True, exist_ok=True)
                (self.root / 'dist/index.html').write_text('<script src="/assets/app.js"></script>', encoding='utf-8')
                (self.root / 'dist/assets/app.js').write_text('built source', encoding='utf-8')
        with patch.object(launcher.shutil, 'which', return_value='available'), patch.object(launcher.subprocess, 'run', side_effect=run):
            launcher.prepare_frontend()
        self.assertFalse(launcher.frontend_needs_build())

    def test_old_build_without_content_record_is_rebuilt_once(self):
        self.build()
        with patch.object(launcher.subprocess, 'run') as run:
            launcher.prepare_frontend()
            run.assert_not_called()
        (self.root / 'dist/.source-state.json').unlink()
        self.assertTrue(launcher.frontend_needs_build())

    def test_source_change_is_detected_with_preserved_checkout_timestamp(self):
        self.build()
        source = self.root / 'src/main.js'
        before = source.stat()
        source.write_text('updated source', encoding='utf-8')
        os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertTrue(launcher.frontend_needs_build())

    def test_missing_or_replaced_page_chunk_is_detected(self):
        self.build()
        chunk = self.root / 'dist/assets/app.js'
        chunk.write_text('wrong source', encoding='utf-8')
        self.assertTrue(launcher.frontend_needs_build())
        chunk.unlink()
        self.assertTrue(launcher.frontend_needs_build())

