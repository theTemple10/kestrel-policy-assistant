"""Fail if anything that looks like a real API key is in a git-tracked file."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"""api_key\s*=\s*['"][^'"]{12,}['"]""", re.IGNORECASE),
    re.compile(r"^[ \t]*(GROQ|OPENAI)_API_KEY[ \t]*=[ \t]*(?!your_[a-z_]+_here[ \t]*$)\S+", re.MULTILINE),
]


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        files = [ROOT / line for line in out.splitlines() if line]
    except (OSError, subprocess.CalledProcessError):  # not a git checkout: scan the tree
        skip = {".git", ".venv", "venv", ".fastembed_cache", "__pycache__", ".pytest_cache"}
        files = [p for p in ROOT.rglob("*") if p.is_file() and not skip & set(p.relative_to(ROOT).parts)]
        files = [p for p in files if p.name != ".env"]
    return [f for f in files if f.is_file()]


def test_env_file_is_not_tracked():
    assert ".env" not in [p.name for p in tracked_files()]


def test_no_secrets_in_tracked_files():
    hits = []
    for path in tracked_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pat in PATTERNS:
            for m in pat.finditer(text):
                hits.append(f"{path.relative_to(ROOT)}: {m.group(0)[:12]}...")
    assert not hits, "Possible secrets found:\n" + "\n".join(hits)


def test_patterns_catch_a_fake_key():
    fake = "GROQ_API_KEY=" + "gsk_" + "A" * 30
    assert any(p.search(fake) for p in PATTERNS)
    assert not any(p.search("GROQ_API_KEY=your_groq_key_here") for p in PATTERNS)
