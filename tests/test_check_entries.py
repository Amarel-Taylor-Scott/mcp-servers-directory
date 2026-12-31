"""The entry check used on pull requests (scripts/check_entries.py)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK = ROOT / "scripts" / "check_entries.py"


def run(*paths) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK), *map(str, paths)],
                          capture_output=True, text=True)


def with_entry(tmp_path: Path, entry: str) -> Path:
    text = (ROOT / "data.py").read_text(encoding="utf-8")
    marker = "SERVERS: list[Server] = [\n"
    assert marker in text
    changed = tmp_path / "data.py"
    changed.write_text(text.replace(marker, marker + entry + "\n"), encoding="utf-8")
    return changed


def test_registry_is_well_formed():
    result = run(ROOT / "data.py")
    assert result.returncode == 0, result.stdout


def test_good_entry_passes(tmp_path):
    changed = with_entry(tmp_path, '    Server("Example Server", "Does one thing.", Category.dev_tools, '
                                   '"Example", install="npx -y example", repo="https://example.com/r"),')
    result = run(changed, ROOT / "data.py")
    assert result.returncode == 0, result.stdout
    assert "new entry 'Example Server'" in result.stdout


def test_bad_entries_are_named(tmp_path):
    for entry, word in [
        ('    Server("Example Server", "Does one thing.", Category.nowhere, "Example", '
         'install="x", repo="https://example.com/r"),', "Category"),
        ('    Server("Example Server", "Does one thing.", Category.dev_tools, "Example", '
         'install="x", repo="https://bit.ly/abc"),', "shortener"),
        ('    Server("Example Server", "Does one thing.", Category.dev_tools, "Example", '
         'install="x", homepage="https://example.com/?utm_source=list"),', "tracking"),
        ('    Server("Example Server", "Does one thing.", Category.dev_tools, "Example", '
         'install="npx mcp-remote https://abc.trycloudflare.com/mcp", repo="https://example.com/r"),', "temporary"),
        ('    Server("Example Server", open("/etc/hostname").read(), Category.dev_tools, "Example", '
         'install="x", repo="https://example.com/r"),', "plain text"),
        ('    print("hello"),', "Server(...)"),
    ]:
        result = run(with_entry(tmp_path, entry), ROOT / "data.py")
        assert result.returncode == 1, entry
        assert word in result.stdout, result.stdout


def test_change_outside_the_list_is_refused(tmp_path):
    changed = tmp_path / "data.py"
    changed.write_text((ROOT / "data.py").read_text(encoding="utf-8") + "\nimport os\n", encoding="utf-8")
    result = run(changed, ROOT / "data.py")
    assert result.returncode == 1
    assert "outside the SERVERS list" in result.stdout
