from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from pauri.cli import main
from pauri.project import load_project


def test_pauri_new_and_load(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["new", "demo-app", "--path", str(tmp_path)])
    assert result.exit_code == 0, result.output

    app_dir = tmp_path / "demo-app"
    assert (app_dir / "pauri.toml").is_file()
    assert (app_dir / "package.json").is_file()
    assert (app_dir / "vite.config.js").is_file()
    assert (app_dir / "index.html").is_file()
    assert (app_dir / "src" / "main.js").is_file()
    assert (app_dir / "src" / "style.css").is_file()
    assert (app_dir / "src-pauri" / "main.py").is_file()

    main_text = (app_dir / "src-pauri" / "main.py").read_text(encoding="utf-8")
    assert "__PAURI_TITLE__" not in main_text
    assert "frontend_url" in main_text

    vite_cfg = (app_dir / "vite.config.js").read_text(encoding="utf-8")
    assert 'base: "./"' in vite_cfg

    pkg = (app_dir / "package.json").read_text(encoding="utf-8")
    assert "demo-app" in pkg
    assert "vite" in pkg

    project = load_project(app_dir)
    assert project.name == "demo-app"
    assert project.entry.parent.name == "src-pauri"
    assert project.frontend_dist.name == "dist-frontend"
    assert project.dev_port == 5173
    assert project.has_vite


def test_cli_help() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "new" in result.output
    assert "dev" in result.output
    assert "build" in result.output


def test_pauri_new_sets_dev_only_debug(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["new", "dbg-app", "--path", str(tmp_path)])
    assert result.exit_code == 0, result.output
    main_text = (tmp_path / "dbg-app" / "src-pauri" / "main.py").read_text(
        encoding="utf-8"
    )
    assert 'os.environ.get("PAURI_DEV") == "1"' in main_text
    assert "debug=True" not in main_text


def test_dev_missing_project_is_clean(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["dev", "--path", str(tmp_path)])
    assert result.exit_code != 0
    assert "pauri.toml" in result.output
    assert "Traceback" not in result.output
