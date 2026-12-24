"""Dependency and startup checks: every import is declared, pinned, locked and really starts the app."""

import ast
import importlib.metadata as metadata
import inspect
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", re.M)

# Imports that MILO must survive without. Each one is guarded in the source.
OPTIONAL = [
    "googleapiclient", "google_auth_oauthlib", "pyautogui", "pygetwindow", "pywinauto", "easyocr", "cv2",
    "pveagle", "noisereduce", "torch", "faster_whisper", "rapidfuzz", "word2number",
    "langchain_ollama", "langchain_community",
]


def _name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _pins(filename):
    return {_name(n): v for n, v in PIN.findall((ROOT / filename).read_text(encoding="utf-8"))}


def _third_party_imports():
    local = {p.stem for p in SRC.rglob("*.py")} | {p.name for p in SRC.iterdir() if p.is_dir()}
    found = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Import):
                found.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                found.add(node.module)
    return {m for m in found if m.split(".")[0] not in sys.stdlib_module_names | local}


def _run(args, cwd):
    # cp1252 is what Windows uses when output is redirected; MILO must still start.
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(SRC), env.get("PYTHONPATH")]))
    return subprocess.run(
        [sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="cp1252", errors="replace", timeout=180
    )


def test_every_source_import_is_declared():
    providers = metadata.packages_distributions()
    # "google" is shared by several packages, so name the one that provides google.auth.
    providers["google"] = ["google-auth"]
    declared = _pins("requirements.txt")
    missing = {
        module
        for module in _third_party_imports()
        if not any(_name(d) in declared for d in providers.get(module.split(".")[0], []))
    }
    assert not missing, f"imported in src/ but not in requirements.txt: {sorted(missing)}"


def test_requirements_are_exact_and_match_the_hashed_lock():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    loose = [line for line in lines if line.strip() and not line.startswith("#") and not PIN.match(line)]
    assert not loose, f"not pinned with ==: {loose}"

    lock = _pins("requirements.lock")
    assert {n: lock.get(n) for n in _pins("requirements.txt")} == _pins("requirements.txt")
    text = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert all("--hash=sha256:" in block for block in re.split(r"\n(?=[a-z0-9])", text) if PIN.match(block))


def test_pyqt5_is_not_the_crashing_build():
    # 5.15.12 crashes in Qt5Core while reading its embedded qt.conf, depending on the install path length.
    assert metadata.version("PyQt5") != "5.15.12"


def test_voice_sdk_accepts_the_calls_milo_makes():
    pveagle = pytest.importorskip("pveagle")
    inspect.signature(pveagle.create_recognizer).bind(access_key="x", speaker_profiles=[object()])
    inspect.signature(pveagle.Eagle.process).bind(None, [0])
    assert hasattr(pveagle.Eagle, "frame_length")
    inspect.signature(pveagle.EagleProfiler.enroll).bind(None, [0])
    for owner, names in (
        (pveagle.EagleProfiler, ("export", "reset", "sample_rate")),
        (pveagle.Eagle, ("reset", "delete")),
        (pveagle.EagleProfile, ("from_bytes", "to_bytes")),
    ):
        assert all(hasattr(owner, name) for name in names)


def test_app_imports_without_optional_packages(tmp_path):
    code = f"""
import sys
class NotInstalled:
    def find_spec(self, name, path=None, target=None):
        if name in {OPTIONAL!r}:
            raise ModuleNotFoundError(name)
sys.meta_path.insert(0, NotInstalled())
import gui.main_window
from integrations.google_service import GoogleService
reply = GoogleService().get_unread_emails_summary()
assert reply["success"] is False and "install" in reply["message"].lower(), reply
assert GoogleService().authenticate(interactive=True) is False
"""
    result = _run(["-c", code], tmp_path)
    assert result.returncode == 0, result.stderr[-2000:]


def test_dependency_checker_reports_missing_and_wrong_versions(tmp_path):
    listed = tmp_path / "requirements.txt"

    def check(text):
        listed.write_text(text, encoding="utf-8")
        return _run([str(ROOT / "scripts" / "check_deps.py"), str(listed)], tmp_path)

    assert check(f"pytest=={metadata.version('pytest')}\n").returncode == 0
    wrong = check("pytest==0.0.1\n")
    assert wrong.returncode == 0 and "0.0.1" in wrong.stdout
    missing = check("no-such-milo-package==1.0\n")
    assert missing.returncode == 1 and "no-such-milo-package" in missing.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="MILO supports Windows only")
def test_powershell_scripts_parse():
    # Windows PowerShell 5.1 reads UTF-8 without a BOM as ANSI, where a tick mark ends a string.
    command = (
        "Get-ChildItem *.ps1 | ForEach-Object { $e=$null; $t=$null;"
        "[void][Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$t,[ref]$e);"
        "if ($e.Count) { $_.Name + ': ' + $e[0].Message } }"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command], cwd=ROOT / "scripts", capture_output=True, text=True
    )
    assert result.returncode == 0 and not result.stdout.strip(), result.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="MILO supports Windows only")
def test_app_starts_and_closes_cleanly(tmp_path):
    result = _run([str(ROOT / "tests" / "startup_cycle.py")], tmp_path)
    assert result.returncode == 0 and "startup cycle OK" in result.stdout, result.stderr[-2000:]
