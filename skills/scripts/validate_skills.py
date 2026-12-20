#!/usr/bin/env python3
"""Validate the skill library against the Agent Skills specification and this library's conventions.

Usage: python3 skills/scripts/validate_skills.py [SKILLS_DIR]

Checks, for every folder that holds a SKILL.md:
  * frontmatter: only known fields; `name` 1-64 chars of a-z, 0-9 and single hyphens, equal to the folder name,
    not containing a reserved word; `description` 1-1024 chars without XML tags; `compatibility` <= 500 chars;
    `metadata` a map of string values;
  * body: under 500 lines; the library's section headings present, in order;
  * links: every relative Markdown link resolves; links from SKILL.md go at most one folder deep;
  * reference files over 100 lines start with a contents line;
  * every JSON file parses and every *.schema.json declares $schema and type.
Standard library only. Exit status 1 when anything fails.
"""
import json
import re
import sys
from pathlib import Path

ALLOWED_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED = ("anthropic", "claude")  # reserved by some hosts; avoided for portability
SECTIONS = ["Purpose", "When to use", "Inputs", "Procedure", "Decision criteria", "Output", "Quality acceptance",
            "Example", "Limitations", "References"]
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
MAX_BODY_LINES = 500


def parse_frontmatter(text: str) -> tuple[dict, str, list[str]]:
    """A strict subset of YAML: `key: value` lines and one level of nested `key: value` under `metadata:`."""
    errors: list[str] = []
    if not text.startswith("---\n"):
        return {}, text, ["SKILL.md must start with a '---' frontmatter block"]
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text, ["frontmatter is not closed with '---'"]
    head, body = text[4:end], text[end + 5:]
    data: dict = {}
    current = None
    for n, line in enumerate(head.splitlines(), 2):
        if not line.strip():
            continue
        if line.startswith("  ") and current == "metadata":
            k, sep, v = line.strip().partition(":")
            if not sep:
                errors.append(f"frontmatter line {n}: expected 'key: value'")
                continue
            v = v.strip()
            if not (len(v) >= 2 and v[0] == v[-1] == '"'):
                errors.append(f"metadata.{k}: value must be a quoted string")
            data["metadata"][k.strip()] = v.strip('"')
            continue
        k, sep, v = line.partition(":")
        if not sep or line.startswith(" "):
            errors.append(f"frontmatter line {n}: expected 'key: value'")
            continue
        k, v = k.strip(), v.strip()
        current = k
        if k == "metadata":
            if v:
                errors.append("metadata must be a nested map")
            data["metadata"] = {}
        else:
            data[k] = v
    return data, body, errors


def check_skill(folder: Path) -> list[str]:
    errs: list[str] = []
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    fm, body, perr = parse_frontmatter(text)
    errs += perr
    for k in fm:
        if k not in ALLOWED_FIELDS:
            errs.append(f"unknown frontmatter field '{k}'")
    name, desc = fm.get("name", ""), fm.get("description", "")
    if not name:
        errs.append("name is required")
    else:
        if not (1 <= len(name) <= 64 and NAME_RE.match(name)):
            errs.append(f"name '{name}' must be 1-64 chars of a-z, 0-9 and single hyphens")
        if name != folder.name:
            errs.append(f"name '{name}' must equal the folder name '{folder.name}'")
        if any(w in name for w in RESERVED):
            errs.append(f"name '{name}' contains a reserved word")
    if not 1 <= len(desc) <= 1024:
        errs.append(f"description must be 1-1024 characters (has {len(desc)})")
    if re.search(r"<[^>]+>", desc) or re.search(r"<[^>]+>", name):
        errs.append("name and description must not contain XML tags")
    if "compatibility" in fm and not 1 <= len(fm["compatibility"]) <= 500:
        errs.append("compatibility must be 1-500 characters")
    lines = body.splitlines()
    if len(lines) >= MAX_BODY_LINES:
        errs.append(f"body has {len(lines)} lines (keep under {MAX_BODY_LINES})")
    headings = [h[3:].strip() for h in lines if h.startswith("## ")]
    pos = -1
    for s in SECTIONS:
        if s not in headings:
            errs.append(f"missing section '## {s}'")
        elif headings.index(s) < pos:
            errs.append(f"section '## {s}' is out of order")
        else:
            pos = headings.index(s)
    errs += check_links(folder / "SKILL.md", body, root=folder, max_depth=1)
    for ref in sorted((folder / "references").glob("*.md")) if (folder / "references").is_dir() else []:
        rtext = ref.read_text(encoding="utf-8")
        rlines = rtext.splitlines()
        if len(rlines) > 100 and not any(x.lower().startswith("contents") for x in rlines[:12]):
            errs.append(f"{ref.relative_to(folder)}: over 100 lines without a contents line near the top")
        errs += check_links(ref, rtext, root=folder, max_depth=None)
    return errs


def check_links(path: Path, text: str, *, root: Path, max_depth: int | None) -> list[str]:
    errs = []
    for target in LINK_RE.findall(text):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        rel = target.split("#", 1)[0]
        if "\\" in rel:
            errs.append(f"{path.name}: link '{target}' must use forward slashes")
        resolved = (path.parent / rel).resolve()
        if not resolved.exists():
            errs.append(f"{path.relative_to(root.parent)}: broken link '{target}'")
        elif max_depth is not None and resolved.is_relative_to(root.resolve()):
            depth = len(resolved.relative_to(root.resolve()).parts) - 1
            if depth > max_depth:
                errs.append(f"{path.name}: link '{target}' is more than {max_depth} level deep")
    return errs


def check_json(base: Path) -> list[str]:
    errs = []
    for f in sorted(base.rglob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            errs.append(f"{f.relative_to(base)}: invalid JSON ({e})")
            continue
        if f.name.endswith(".schema.json") and not ({"$schema", "type"} <= set(data)):
            errs.append(f"{f.relative_to(base)}: a schema needs $schema and type")
    return errs


def main(argv: list[str]) -> int:
    base = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    skills = sorted(p.parent for p in base.glob("*/SKILL.md"))
    if not skills:
        print(f"No skills found under {base}")
        return 1
    failed = 0
    for folder in skills:
        errs = check_skill(folder)
        lines = len((folder / "SKILL.md").read_text(encoding="utf-8").splitlines())
        print(f"{'FAIL' if errs else 'ok  '} {folder.name} ({lines} lines)")
        for e in errs:
            print(f"     - {e}")
        failed += bool(errs)
    readme = base / "README.md"
    other = check_json(base) + (check_links(readme, readme.read_text(encoding="utf-8"), root=base, max_depth=None)
                                if readme.exists() else [])
    for e in other:
        print(f"FAIL {e}")
    print(f"\n{len(skills)} skills, {failed} failing, {len(other)} other problems")
    return 1 if failed or other else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
