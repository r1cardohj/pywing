"""Version-matched agent guides bundled with pywing and installable skill stubs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
SKILLS_DIR = PACKAGE_DIR / "skills"
STUB_TEMPLATE_DIR = PACKAGE_DIR / "templates" / "skills" / "pywing-skills"
STUB_NAME = "pywing-skills"


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    text: str


def _front_matter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def _load_skill_file(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8")
    meta = _front_matter(text)
    name = meta.get("name") or path.parent.name
    return Skill(name=name, description=meta.get("description", ""), text=text)


def list_skills() -> list[Skill]:
    if not SKILLS_DIR.is_dir():
        return []
    skills = [
        _load_skill_file(child / "SKILL.md")
        for child in SKILLS_DIR.iterdir()
        if child.is_dir() and (child / "SKILL.md").is_file()
    ]
    return sorted(skills, key=lambda s: s.name)


def get_skill(name: str) -> Skill:
    for skill in list_skills():
        if skill.name == name:
            return skill
    raise KeyError(name)


def install_skills(target: Path) -> list[Path]:
    """Write or update the pywing-skills stub in .agents/skills and .claude/skills.

    Only files belonging to pywing-skills are written; other skills, extra files
    inside other skill directories, and .claude/settings.json are untouched.
    Copies (not symlinks) are used so Windows checkouts without symlink support work.
    """
    target = target.resolve()
    if not target.is_dir():
        raise NotADirectoryError(f"not a directory: {target}")
    stub_text = (STUB_TEMPLATE_DIR / "SKILL.md").read_text(encoding="utf-8")
    openai_text = (STUB_TEMPLATE_DIR / "agents" / "openai.yaml").read_text(
        encoding="utf-8"
    )
    files = {
        Path(".agents/skills") / STUB_NAME / "SKILL.md": stub_text,
        Path(".agents/skills") / STUB_NAME / "agents" / "openai.yaml": openai_text,
        Path(".claude/skills") / STUB_NAME / "SKILL.md": stub_text,
    }
    written: list[Path] = []
    for rel, content in files.items():
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8", newline="\n")
        written.append(dest)
    return written
