"""Check that the entries in data.py are well formed.

Usage:
    python scripts/check_entries.py data.py              # check every entry
    python scripts/check_entries.py data.py base/data.py # check what changed

The file is read as text and parsed. Nothing in it is imported or run, so the
check is safe on a pull request from anybody. Standard library only.
"""

from __future__ import annotations

import ast
import sys
from urllib.parse import urlsplit

FIELDS = ("name", "description", "category", "maintainer", "official", "transports",
          "language", "install", "repo", "homepage", "auth_required", "tags")
TEXT_FIELDS = {"name", "description", "maintainer", "language", "install", "repo", "homepage"}
BOOL_FIELDS = {"official", "auth_required"}
MAX_DESCRIPTION = 250
SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "is.gd", "ow.ly", "buff.ly",
              "cutt.ly", "rebrand.ly", "lnkd.in", "t.ly", "shorturl.at", "rb.gy"}
TEMPORARY_HOSTS = ("trycloudflare.com", "ngrok.io", "ngrok.app", "ngrok-free.app",
                   "loca.lt", "localhost", "127.0.0.1")
TRACKING_KEYS = ("utm_", "ref", "referrer", "fbclid", "gclid", "aff", "affiliate")


def enum_members(tree: ast.Module, class_name: str) -> set[str]:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {t.id for stmt in node.body if isinstance(stmt, ast.Assign)
                    for t in stmt.targets if isinstance(t, ast.Name)}
    return set()


def servers_list(tree: ast.Module) -> ast.List | None:
    for node in tree.body:
        target = None
        if isinstance(node, ast.AnnAssign):
            target, value = node.target, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        if isinstance(target, ast.Name) and target.id == "SERVERS" and isinstance(value, ast.List):
            return value
    return None


def literal(node: ast.expr, field: str, enums: dict[str, set[str]]):
    """Return the plain value of one argument, or raise ValueError."""
    if field in TEXT_FIELDS:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        raise ValueError(f"{field} must be a plain text in quotes")
    if field in BOOL_FIELDS:
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return node.value
        raise ValueError(f"{field} must be True or False")
    if field == "category":
        return enum_value(node, "Category", enums)
    if field == "transports":
        if isinstance(node, ast.Tuple) and node.elts:
            return tuple(enum_value(e, "Transport", enums) for e in node.elts)
        raise ValueError("transports must look like (Transport.http,)")
    if field == "tags":
        if isinstance(node, ast.Tuple) and all(
                isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
            return tuple(e.value for e in node.elts)
        raise ValueError('tags must look like ("one", "two")')
    raise ValueError(f"unknown field {field}")


def enum_value(node: ast.expr, enum: str, enums: dict[str, set[str]]) -> str:
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == enum and node.attr in enums[enum]):
        return node.attr
    choices = ", ".join(sorted(enums[enum]))
    raise ValueError(f"must be {enum}.<one of: {choices}>")


def read_entry(node: ast.expr, enums: dict[str, set[str]]) -> tuple[dict, list[str]]:
    problems: list[str] = []
    entry: dict = {}
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "Server"):
        return entry, ["every item of SERVERS must be a Server(...) entry and nothing else"]
    if len(node.args) > len(FIELDS):
        return entry, ["too many arguments"]
    pairs = list(zip(FIELDS, node.args))
    for kw in node.keywords:
        if kw.arg is None or kw.arg not in FIELDS:
            problems.append(f"unknown field {kw.arg!r}")
        else:
            pairs.append((kw.arg, kw.value))
    for field, value in pairs:
        if field in entry:
            problems.append(f"{field} is given twice")
            continue
        try:
            entry[field] = literal(value, field, enums)
        except ValueError as err:
            problems.append(str(err))
    return entry, problems


def check_url(field: str, url: str) -> list[str]:
    problems = []
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return [f"{field} must be a full https:// address"]
    if host in SHORTENERS:
        problems.append(f"{field} uses a link shortener; give the real address")
    if any(host == h or host.endswith("." + h) for h in TEMPORARY_HOSTS):
        problems.append(f"{field} points to a temporary tunnel or a local address")
    for key in (pair.split("=")[0].lower() for pair in parts.query.split("&") if pair):
        if any(key == t or (t.endswith("_") and key.startswith(t)) for t in TRACKING_KEYS):
            problems.append(f"{field} carries a tracking parameter ({key}); remove it")
    if parts.username or parts.password:
        problems.append(f"{field} must not contain a user name or password")
    return problems


def check_entry(entry: dict) -> list[str]:
    problems = []
    for field in ("name", "description", "category", "maintainer"):
        value = entry.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            problems.append(f"{field} is missing")
    for field in TEXT_FIELDS & entry.keys():
        text = entry[field]
        if "\n" in text or "\r" in text:
            problems.append(f"{field} must be one line")
        if any(ord(c) < 32 or 0x200B <= ord(c) <= 0x200F or 0x202A <= ord(c) <= 0x202E
               or 0x2060 <= ord(c) <= 0x2064 or ord(c) == 0xFEFF for c in text):
            problems.append(f"{field} contains hidden characters")
        if text != text.strip():
            problems.append(f"{field} starts or ends with a space")
    if len(entry.get("description", "")) > MAX_DESCRIPTION:
        problems.append(f"description is longer than {MAX_DESCRIPTION} characters; "
                        "one factual sentence is enough")
    if "|" in entry.get("name", "") + entry.get("description", ""):
        problems.append("name and description must not contain the | sign (it breaks the table)")
    if not entry.get("repo") and not entry.get("homepage"):
        problems.append("give a repo or a homepage address")
    if not entry.get("install", "").strip():
        problems.append("install is missing (a command, or the address of a remote server)")
    for field in ("repo", "homepage"):
        if entry.get(field):
            problems.extend(check_url(field, entry[field]))
    for word in entry.get("install", "").split():
        if word.startswith(("http://", "https://")):
            problems.extend(p for p in check_url("install", word) if "tracking" not in p)
    return problems


def load(path: str) -> tuple[ast.Module, list[tuple[int, dict, list[str]]]]:
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=path)
    enums = {"Category": enum_members(tree, "Category"),
             "Transport": enum_members(tree, "Transport")}
    found = servers_list(tree)
    if found is None:
        raise SystemExit(f"{path}: no SERVERS list found")
    rows = []
    for node in found.elts:
        entry, problems = read_entry(node, enums)
        if not problems:
            problems = check_entry(entry)
        rows.append((node.lineno, entry, problems))
    return tree, rows


def rest_of_file(tree: ast.Module) -> str:
    """The file without the items of SERVERS, to see whether anything else changed."""
    found = servers_list(tree)
    kept, found.elts = found.elts, []
    try:
        return ast.dump(tree)
    finally:
        found.elts = kept


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    tree, rows = load(argv[1])
    errors: list[str] = []
    notes: list[str] = []

    seen: dict[str, int] = {}
    for line, entry, _ in rows:
        name = entry.get("name", "")
        if name and name.lower() in seen:
            errors.append(f"line {line}: the name {name!r} is already used on line {seen[name.lower()]}")
        seen.setdefault(name.lower(), line)

    to_check = rows
    if len(argv) == 3:
        base_tree, base_rows = load(argv[2])
        base = {e.get("name"): e for _, e, _ in base_rows}
        new_names = {e.get("name") for _, e, _ in rows}
        to_check = [(line, e, p) for line, e, p in rows if base.get(e.get("name")) != e]
        if rest_of_file(tree) != rest_of_file(base_tree):
            errors.append("data.py changed outside the SERVERS list; "
                          "a new server needs only one Server(...) entry")
        for line, entry, _ in to_check:
            if entry.get("name") in base:
                notes.append(f"line {line}: changes the existing entry {entry.get('name')!r}")
            else:
                notes.append(f"line {line}: new entry {entry.get('name', '?')!r}")
        for name in base:
            if name not in new_names:
                notes.append(f"removes the entry {name!r}")
        if not to_check and not errors:
            notes.append("no entry changed")

    for line, entry, problems in to_check:
        for problem in problems:
            errors.append(f"line {line} ({entry.get('name', '?')}): {problem}")

    for note in notes:
        print("note:", note)
    for error in errors:
        print("problem:", error)
    if errors:
        print(f"\n{len(errors)} problem(s). See CONTRIBUTING.md for the form of an entry.")
        return 1
    print(f"All good: {len(to_check)} entr{'y' if len(to_check) == 1 else 'ies'} checked, well formed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
