import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app
import engine


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="ACS test ")))
        self.enterContext(patch.object(app, "FROZEN", True))
        self.executable = str(self.root / "ACS Subtitle Studio.exe")
        self.enterContext(patch.object(sys, "executable", self.executable))

    def test_dialog_reuses_executable_and_returns_unicode_path(self):
        selection = str(self.root / "සිංහල උපසිරැසි.srt")
        answer = subprocess.CompletedProcess([], 0, stdout=json.dumps(selection).encode())
        with patch.object(app.subprocess, "run", return_value=answer) as run:
            chosen = app.Studio(self.root).dialog("save", "test.srt")
        self.assertEqual(chosen, selection)
        self.assertEqual(run.call_args.args[0][:3], [self.executable, "--pick", "save"])

    def test_frozen_job_skips_pip_and_runs_bundled_engine(self):
        job = app.Job(7, {"action": "generate"}, self.root)

        def execute(command, worker):
            self.assertTrue(worker)
            self.assertEqual(command, [self.executable, "--worker", str(job.request)])
            engine.main(command[-1])
            return 0

        job.execute = Mock(side_effect=execute)
        with patch.object(engine, "run", return_value={"cues": []}) as work:
            job.run()
        self.assertEqual(job.status, "done", job.error)
        job.execute.assert_called_once()
        work.assert_called_once_with(job.config)
        self.assertEqual(json.loads(job.result.read_text(encoding="utf-8")), {"cues": []})
        self.assertFalse(job.request.exists())
