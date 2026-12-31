"""Bounded unittest execution with a clean environment and process-tree cleanup."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


# Read counts from TestResult, independently of text printed by the solution.
_RUN_SUITE = """
import json, sys, unittest
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[2:])
result = unittest.TextTestRunner(verbosity=2).run(suite)
with open(sys.argv[1], "w", encoding="utf8") as out:
    json.dump([result.testsRun, len(result.skipped)], out)
sys.exit(0 if result.wasSuccessful() else 1)
"""


def execute_tests(directory: Path, *, allowed=False, timeout=10, cancelled=None, inherited_count=None) -> dict:
    if not allowed:
        return {"status": "not_run", "passed": None, "tests_run": None, "output": "未开启测试执行。", "exit_code": None}
    environment = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "LANG", "LC_ALL"}}
    environment.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    started, reason = time.monotonic(), ""
    if inherited_count is None:
        # Standalone replay of an extracted bundle has no controller state.
        inherited_count = 0
        while inherited_count < 16 and (directory / f"test_inherited_{inherited_count+1:02d}.py").is_file():
            inherited_count += 1
    modules = ["test_solution"] + [f"test_inherited_{i:02d}" for i in range(1, inherited_count + 1)]
    with tempfile.TemporaryFile() as output, tempfile.TemporaryDirectory() as scratch:
        summary = Path(scratch) / "counts.json"
        process = subprocess.Popen([sys.executable, "-c", _RUN_SUITE, str(summary), *modules],
                                   cwd=directory, env=environment, stdout=output, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, start_new_session=os.name != "nt")
        while process.poll() is None:
            if cancelled and cancelled.is_set():
                reason = "cancelled"
            elif time.monotonic() - started > timeout:
                reason = "timeout"
            elif output.tell() > 65536:
                reason = "output_limit"
            if reason:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=5)
                else:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                if process.poll() is None:
                    process.kill()
                break
            time.sleep(.02)
        process.wait(timeout=5)
        output.seek(0)
        text = re.sub(r"\r+\n", "\n", output.read(65537).decode("utf-8", errors="replace"))
        text = text.replace(str(directory.resolve()), ".").replace(str(Path.home()), "~")
        if not reason and len(text) > 65536:
            reason = "output_limit"
        try:
            tests_run, skipped = json.loads(summary.read_text(encoding="utf8"))
            if not all(type(n) is int and n >= 0 for n in (tests_run, skipped)):
                raise ValueError
        except (OSError, ValueError, TypeError):
            tests_run, skipped = None, None
    if not reason and not tests_run:
        reason = "no_tests" if process.returncode == 0 else "failed"
    elif not reason and skipped and process.returncode == 0:
        reason = "incomplete"
        text += f"\n未通过验收：有 {skipped} 项测试被跳过。\n"
    return {"status": reason or ("passed" if process.returncode == 0 else "failed"),
            "passed": process.returncode == 0 and not reason, "tests_run": tests_run,
            "modules": modules, "skipped": skipped, "output": text[:65536], "exit_code": process.returncode,
            "duration": round(time.monotonic() - started, 3)}
