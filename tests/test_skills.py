from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from pywing.cli import main
from pywing.skills import (
    STUB_TEMPLATE_DIR,
    get_skill,
    install_skills,
    list_skills,
)


def test_bundled_skills_have_valid_front_matter() -> None:
    skills = list_skills()
    assert [s.name for s in skills] == ["automation", "development", "testing"]
    for skill in skills:
        assert skill.description
        assert skill.text.startswith(f"---\nname: {skill.name}\n")
        assert f"\ndescription: {skill.description}\n" in skill.text
    assert get_skill("development").text == skills[1].text


def test_get_unknown_skill_raises_key_error() -> None:
    with pytest.raises(KeyError):
        get_skill("does-not-exist")


def test_skills_cli_list_and_default() -> None:
    runner = CliRunner()
    for args in (["skills"], ["skills", "list"]):
        result = runner.invoke(main, args)
        assert result.exit_code == 0, result.output
        assert "pyw skills get <name>" in result.output
        assert "development" in result.output
        assert "testing" in result.output


def test_skills_cli_get_and_unknown() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["skills", "get", "development"])
    assert result.exit_code == 0, result.output
    assert result.output == get_skill("development").text

    missing = runner.invoke(main, ["skills", "get", "nope"])
    assert missing.exit_code != 0
    assert "nope" in missing.output
    assert "development" in missing.output
    assert "testing" in missing.output


def test_install_skills_preserves_custom_files_and_is_idempotent(
    tmp_path: Path,
) -> None:
    preserved = {
        "main.py": "print('hi')\n",
        ".agents/skills/custom/SKILL.md": "custom skill",
        ".agents/skills/pywing-skills/references/local.md": "local reference",
        ".claude/skills/custom/SKILL.md": "claude custom",
        ".claude/settings.json": '{"permissions": {}}',
    }
    for rel, content in preserved.items():
        full = tmp_path / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")

    claude_skill = tmp_path / ".claude/skills/pywing-skills/SKILL.md"
    agents_skill = tmp_path / ".agents/skills/pywing-skills/SKILL.md"
    openai_yaml = tmp_path / ".agents/skills/pywing-skills/agents/openai.yaml"
    want_stub = (STUB_TEMPLATE_DIR / "SKILL.md").read_text(encoding="utf-8")
    want_openai = (STUB_TEMPLATE_DIR / "agents" / "openai.yaml").read_text(
        encoding="utf-8"
    )

    for phase in ("install", "repeat"):
        written = install_skills(tmp_path)
        assert len(written) == 3
        assert claude_skill.read_text(encoding="utf-8") == want_stub
        assert agents_skill.read_text(encoding="utf-8") == want_stub
        assert openai_yaml.read_text(encoding="utf-8") == want_openai
        assert not (tmp_path / ".claude/skills/pywing-skills/agents").exists()
        for rel, content in preserved.items():
            assert (tmp_path / rel).read_text(encoding="utf-8") == content
        if phase == "install":
            agents_skill.write_text("stale stub", encoding="utf-8")


def test_skills_install_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["skills", "install", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert ".agents/skills/pywing-skills/SKILL.md" in result.output
    assert ".claude/skills/pywing-skills/SKILL.md" in result.output
    assert (tmp_path / ".agents/skills/pywing-skills/SKILL.md").is_file()

    default_dir = tmp_path / "cwd-install"
    default_dir.mkdir()
    monkeypatch.chdir(default_dir)
    default_result = runner.invoke(main, ["skills", "install"])
    assert default_result.exit_code == 0, default_result.output
    assert (default_dir / ".claude/skills/pywing-skills/SKILL.md").is_file()


def test_skills_install_errors(tmp_path: Path) -> None:
    runner = CliRunner()
    missing = runner.invoke(main, ["skills", "install", str(tmp_path / "nope")])
    assert missing.exit_code != 0

    blocker_file = tmp_path / "plain-file"
    blocker_file.write_text("x", encoding="utf-8")
    on_file = runner.invoke(main, ["skills", "install", str(blocker_file)])
    assert on_file.exit_code != 0

    blocked_dir = tmp_path / "blocked"
    blocked_dir.mkdir()
    (blocked_dir / ".agents").write_text("not a dir", encoding="utf-8")
    blocked = runner.invoke(main, ["skills", "install", str(blocked_dir)])
    assert blocked.exit_code != 0
    assert "Error:" in blocked.output
    assert "Traceback" not in blocked.output


@pytest.mark.parametrize("use_ts", [True, False])
def test_scaffold_installs_skill_stubs_without_agents_md(
    tmp_path: Path, use_ts: bool
) -> None:
    runner = CliRunner()
    args = ["new", "my-app", "--path", str(tmp_path)]
    if not use_ts:
        args.append("--js")
    result = runner.invoke(main, args)
    assert result.exit_code == 0, result.output
    app = tmp_path / "my-app"
    want_stub = (STUB_TEMPLATE_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert (app / ".agents/skills/pywing-skills/SKILL.md").read_text(
        encoding="utf-8"
    ) == want_stub
    assert (app / ".agents/skills/pywing-skills/agents/openai.yaml").is_file()
    assert (app / ".claude/skills/pywing-skills/SKILL.md").read_text(
        encoding="utf-8"
    ) == want_stub
    assert not (app / "AGENTS.md").exists()
