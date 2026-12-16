from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner

from pywing.cli import main
from pywing.project import load_project


def test_pywing_new_and_load(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["new", "demo-app", "--path", str(tmp_path)])
    assert result.exit_code == 0, result.output

    app_dir = tmp_path / "demo-app"
    assert (app_dir / "pywing.toml").is_file()
    assert (app_dir / "package.json").is_file()
    assert (app_dir / "vite.config.js").is_file()
    assert (app_dir / "index.html").is_file()
    assert (app_dir / "src" / "main.js").is_file()
    assert (app_dir / "src" / "style.css").is_file()
    assert (app_dir / "src" / "pywing.d.ts").is_file()
    assert (app_dir / "src-pywing" / "main.py").is_file()

    main_text = (app_dir / "src-pywing" / "main.py").read_text(encoding="utf-8")
    assert "__PYWING_TITLE__" not in main_text
    assert "title=" not in main_text
    assert "width=" not in main_text
    assert "height=" not in main_text
    assert "base_dir=ROOT" in main_text

    toml_text = (app_dir / "pywing.toml").read_text(encoding="utf-8")
    assert 'title = "demo-app"' in toml_text
    assert "width = 960" in toml_text
    assert "height = 640" in toml_text
    assert 'before_dev_command = "npm run dev"' in toml_text
    assert 'before_build_command = "npm run build"' in toml_text
    assert 'bundle = "dir"' in toml_text
    assert "sign = true" in toml_text
    assert "notarize = false" in toml_text
    assert 'signing_identity = "Developer ID Application:' in toml_text
    assert 'notarize_keychain_profile = "pywing-notary"' in toml_text
    assert "prune_stdlib = true" in toml_text
    assert "include_stdlib" in toml_text
    assert "exclude_stdlib" in toml_text

    vite_cfg = (app_dir / "vite.config.js").read_text(encoding="utf-8")
    assert 'base: "./"' in vite_cfg
    assert "port: 5173" in vite_cfg
    assert "strictPort: true" in vite_cfg

    pkg = (app_dir / "package.json").read_text(encoding="utf-8")
    assert "demo-app" in pkg
    assert "vite" in pkg
    assert '"@pywing/api": "^0.0.4"' in pkg
    main_js = (app_dir / "src" / "main.js").read_text(encoding="utf-8")
    assert 'from "@pywing/api"' in main_js
    assert 'invoke("greet"' in main_js
    assert 'invoke("stream_greet"' in main_js
    assert 'listen("greet-progress"' in main_js
    assert "async def stream_greet" in main_text
    assert "emit(" in main_text

    project = load_project(app_dir)
    assert project.name == "demo-app"
    assert project.entry.parent.name == "src-pywing"
    assert project.title == "demo-app"
    assert project.width == 960
    assert project.height == 640
    assert project.url == "pywing://localhost/"
    assert project.before_dev_command == "npm run dev"
    assert project.before_build_command == "npm run build"
    assert project.frontend_dist.name == "dist-frontend"
    assert project.dev_port == 5173
    assert project.dev_url == "http://127.0.0.1:5173"
    assert project.uses_dev_server
    assert project.fast_options.bundle == "dir"
    assert project.fast_options.sign is True
    assert project.fast_options.notarize is False
    assert project.fast_options.prune_stdlib is True
    assert project.fast_options.include_stdlib == ()
    assert project.fast_options.exclude_stdlib == ()


def test_cli_help() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "new" in result.output
    assert "init" in result.output
    assert "dev" in result.output
    assert "build" in result.output

    init_help = runner.invoke(main, ["init", "--help"])
    assert init_help.exit_code == 0
    assert "current directory" in init_help.output.lower()
    assert "toml-only" not in init_help.output
    assert "--force" not in init_help.output


def _assert_scaffolded_app(app_dir: Path, *, name: str, title: str | None = None) -> None:
    expected_title = title if title is not None else name
    assert (app_dir / "pywing.toml").is_file()
    assert (app_dir / "package.json").is_file()
    assert (app_dir / "vite.config.js").is_file()
    assert (app_dir / "index.html").is_file()
    assert (app_dir / "src" / "main.js").is_file()
    assert (app_dir / "src" / "style.css").is_file()
    assert (app_dir / "src" / "pywing.d.ts").is_file()
    assert (app_dir / "src-pywing" / "main.py").is_file()
    assert not (app_dir / "src_pywing").exists()

    pkg = (app_dir / "package.json").read_text(encoding="utf-8")
    assert name in pkg
    assert "__PYWING_NAME__" not in pkg

    index = (app_dir / "index.html").read_text(encoding="utf-8")
    assert expected_title in index
    assert "__PYWING_TITLE__" not in index

    project = load_project(app_dir)
    assert project.name == name
    assert project.title == expected_title
    assert project.entry.parent.name == "src-pywing"
    assert project.before_dev_command == "npm run dev"
    assert project.uses_dev_server


def test_pywing_init_scaffolds_cwd(tmp_path: Path, monkeypatch) -> None:
    app_dir = tmp_path / "cwd-app"
    app_dir.mkdir()
    # Simulate a prior `uv init`: project metadata may already exist.
    (app_dir / "pyproject.toml").write_text(
        '[project]\nname = "cwd-app"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    (app_dir / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    (app_dir / "README.md").write_text("# cwd-app\n", encoding="utf-8")

    monkeypatch.chdir(app_dir)
    runner = CliRunner()
    result = runner.invoke(main, ["init"])
    assert result.exit_code == 0, result.output
    assert "Created" in result.output
    assert "src-pywing" in result.output

    _assert_scaffolded_app(app_dir, name="cwd-app")
    gitignore = (app_dir / ".gitignore").read_text(encoding="utf-8")
    assert ".venv/" in gitignore
    assert "node_modules/" in gitignore
    assert "dist-frontend/" in gitignore
    assert (app_dir / "pyproject.toml").is_file()
    assert (app_dir / "README.md").read_text(encoding="utf-8") == "# cwd-app\n"


def test_pywing_init_with_name_option(tmp_path: Path, monkeypatch) -> None:
    app_dir = tmp_path / "folder"
    app_dir.mkdir()
    monkeypatch.chdir(app_dir)
    result = CliRunner().invoke(main, ["init", "--name", "fancy-app"])
    assert result.exit_code == 0, result.output
    _assert_scaffolded_app(app_dir, name="fancy-app", title="fancy-app")


def test_pywing_init_refuses_conflicts(tmp_path: Path, monkeypatch) -> None:
    app_dir = tmp_path / "taken"
    app_dir.mkdir()
    (app_dir / "package.json").write_text("{}", encoding="utf-8")
    (app_dir / "pywing.toml").write_text("[app]\nname = \"x\"\n", encoding="utf-8")
    monkeypatch.chdir(app_dir)

    result = CliRunner().invoke(main, ["init"])
    assert result.exit_code != 0
    assert "refusing" in result.output
    assert "package.json" in result.output
    assert "pywing.toml" in result.output
    # Did not clobber the pre-existing package.json.
    assert (app_dir / "package.json").read_text(encoding="utf-8") == "{}"
    assert not (app_dir / "src-pywing").exists()
    assert not (app_dir / "vite.config.js").exists()


def test_pywing_init_refuses_existing_src_files(tmp_path: Path, monkeypatch) -> None:
    app_dir = tmp_path / "has-src"
    (app_dir / "src").mkdir(parents=True)
    (app_dir / "src" / "main.js").write_text("// mine\n", encoding="utf-8")
    monkeypatch.chdir(app_dir)

    result = CliRunner().invoke(main, ["init"])
    assert result.exit_code != 0
    assert "src/main.js" in result.output
    assert (app_dir / "src" / "main.js").read_text(encoding="utf-8") == "// mine\n"


def test_pywing_new_sets_dev_only_debug(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["new", "dbg-app", "--path", str(tmp_path)])
    assert result.exit_code == 0, result.output
    main_text = (tmp_path / "dbg-app" / "src-pywing" / "main.py").read_text(
        encoding="utf-8"
    )
    assert 'os.environ.get("PYWING_DEV") == "1"' in main_text
    assert "debug=True" not in main_text


def test_dev_missing_project_is_clean(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["dev", "--path", str(tmp_path)])
    assert result.exit_code != 0
    assert "pywing.toml" in result.output
    assert "Traceback" not in result.output


def _demo_project(tmp_path: Path, build_mode: str) -> Path:
    app_dir = tmp_path / "demo"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "dist-frontend").mkdir()
    (app_dir / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (app_dir / "dist-frontend" / "index.html").write_text("", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "demo"\nentry = "src-pywing/main.py"\n'
        f'title = "Demo"\n\n[build]\nmode = "{build_mode}"\n',
        encoding="utf-8",
    )
    return app_dir


def _run_build(monkeypatch, app_dir: Path, *extra: str):
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    commands = []

    def fake_run(cmd, **kwargs):
        commands.append(cmd)

    monkeypatch.setattr("pywing.cli.subprocess.run", fake_run)
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend", *extra]
    )
    return result, commands


@pytest.mark.parametrize(
    ("build_mode", "nuitka_mode", "folder_name"),
    [("onefile", "--onefile", None), ("standalone", "--standalone", "demo.dist")],
)
def test_macos_build_defaults_to_single_binary(
    monkeypatch, tmp_path: Path, build_mode: str, nuitka_mode: str, folder_name: str | None
) -> None:
    app_dir = _demo_project(tmp_path, build_mode)
    result, commands = _run_build(monkeypatch, app_dir)

    assert result.exit_code == 0, result.output
    assert len(commands) == 1
    cmd = commands[0]
    assert nuitka_mode in cmd
    assert "--include-package=pywing.platforms.mac" in cmd
    assert any(
        arg.startswith("--include-data-files=") and arg.endswith("=pywing.toml")
        for arg in cmd
    )
    # Nuitka blocks PyObjC's Foundation outside app mode; pywing opts out.
    assert "--disable-plugin=options-nanny" in cmd
    # No app bundle unless it is asked for.
    assert not any(arg.startswith(("--mode=app", "--macos-app")) for arg in cmd)
    assert not any("windows-console-mode" in arg for arg in cmd)
    assert (f"--output-folder-name={folder_name}" in cmd) is (folder_name is not None)


def _append_build_options(app_dir: Path, extra: str) -> None:
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8") + extra, encoding="utf-8"
    )


def test_macos_build_uses_configured_bundle_app(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    _append_build_options(app_dir, 'bundle = "app"\n')
    result, commands = _run_build(monkeypatch, app_dir)

    assert result.exit_code == 0, result.output
    cmd = commands[0]
    assert "--mode=app" in cmd
    assert "--macos-app-name=Demo" in cmd
    assert "--disable-plugin=options-nanny" not in cmd


def test_cli_bundle_overrides_configured_bundle(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    _append_build_options(app_dir, 'bundle = "app"\n')
    result, commands = _run_build(monkeypatch, app_dir, "--bundle", "dir")

    assert result.exit_code == 0, result.output
    cmd = commands[0]
    assert "--onefile" in cmd
    assert "--disable-plugin=options-nanny" in cmd
    assert not any(arg.startswith(("--mode=app", "--macos-app")) for arg in cmd)


@pytest.mark.parametrize("fmt", ["dmg", "zip"])
def test_configured_outer_bundle_requires_fast(
    monkeypatch, tmp_path: Path, fmt: str
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    _append_build_options(app_dir, f'bundle = "{fmt}"\n')
    result, commands = _run_build(monkeypatch, app_dir)

    assert result.exit_code != 0
    assert commands == []
    assert (
        f'[build].bundle = "{fmt}" is only supported with --fast'
        in result.output
    )


def test_configured_macos_bundle_rejected_off_macos(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    _append_build_options(app_dir, 'bundle = "app"\n')
    result, commands = _run_build_on(monkeypatch, "linux", app_dir)

    assert result.exit_code != 0
    assert commands == []
    assert '[build].bundle = "app" is only supported on macOS' in result.output


@pytest.mark.parametrize(
    ("build_mode", "nuitka_mode", "artifact_name"),
    [("onefile", "app", "demo-onefile"), ("standalone", "app-dist", "demo")],
)
def test_macos_build_app_bundle(
    monkeypatch, tmp_path: Path, build_mode: str, nuitka_mode: str, artifact_name: str
) -> None:
    app_dir = _demo_project(tmp_path, build_mode)
    result, commands = _run_build(monkeypatch, app_dir, "--bundle", "app")

    assert result.exit_code == 0, result.output
    assert len(commands) == 1
    cmd = commands[0]
    assert f"--mode={nuitka_mode}" in cmd
    assert f"--output-folder-name={artifact_name}.app" in cmd
    assert "--macos-app-name=Demo" in cmd
    assert "--macos-app-mode=gui" in cmd
    assert "--include-package=pywing.platforms.mac" in cmd
    assert "--disable-plugin=options-nanny" not in cmd
    assert any(
        arg.startswith("--include-data-files=") and arg.endswith("=pywing.toml")
        for arg in cmd
    )


@pytest.mark.parametrize("bundle_format", ["app", "dmg", "zip"])
def test_bundle_rejected_off_macos(
    monkeypatch, tmp_path: Path, bundle_format: str
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    monkeypatch.setattr("pywing.cli.sys.platform", "win32")
    result = CliRunner().invoke(
        main,
        [
            "build",
            "--path",
            str(app_dir),
            "--skip-frontend",
            "--bundle",
            bundle_format,
        ],
    )
    assert result.exit_code != 0
    assert f"--bundle {bundle_format}" in result.output


def test_app_flag_removed(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend", "--app"]
    )
    assert result.exit_code != 0
    assert "No such option '--app'" in result.output


def _run_build_on(monkeypatch, platform: str, app_dir: Path, *extra: str):
    monkeypatch.setattr("pywing.cli.sys.platform", platform)
    commands = []

    def fake_run(cmd, **kwargs):
        commands.append(cmd)

    monkeypatch.setattr("pywing.cli.subprocess.run", fake_run)
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend", *extra]
    )
    return result, commands


@pytest.mark.parametrize(
    ("build_mode", "nuitka_mode", "folder_name"),
    [("onefile", "--onefile", None), ("standalone", "--standalone", "demo.dist")],
)
def test_linux_build_flags(
    monkeypatch, tmp_path: Path, build_mode: str, nuitka_mode: str, folder_name: str | None
) -> None:
    app_dir = _demo_project(tmp_path, build_mode)
    result, commands = _run_build_on(monkeypatch, "linux", app_dir)

    assert result.exit_code == 0, result.output
    assert len(commands) == 1
    cmd = commands[0]
    assert nuitka_mode in cmd
    assert "--include-package=pywing.platforms.linux" in cmd
    assert "--include-package=objc" not in cmd
    assert "--include-package=AppKit" not in cmd
    assert "--include-package=pywing.platforms.mac" not in cmd
    assert any(
        arg.startswith("--include-data-dir=") and "dist-frontend=dist-frontend" in arg
        for arg in cmd
    )
    assert any(
        arg.startswith("--include-data-files=") and arg.endswith("=pywing.toml")
        for arg in cmd
    )
    # Artifact name must not be a Windows .exe (sys.executable may be python.exe).
    output_name = next(
        arg.split("=", 1)[1] for arg in cmd if arg.startswith("--output-filename=")
    )
    assert not output_name.endswith(".exe")
    assert (f"--output-folder-name={folder_name}" in cmd) is (folder_name is not None)
    assert "Built" in result.output or "Build finished" in result.output


def test_static_build_bundles_configured_frontend_dist(monkeypatch, tmp_path: Path) -> None:
    app_dir = tmp_path / "static-demo"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src").mkdir()
    (app_dir / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (app_dir / "src" / "index.html").write_text("<html></html>", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "static-demo"\nentry = "src-pywing/main.py"\n\n'
        '[build]\nfrontend_dir = "src"\nfrontend_dist = "src"\n',
        encoding="utf-8",
    )
    result, commands = _run_build_on(
        monkeypatch, "linux", app_dir, "--skip-frontend"
    )
    assert result.exit_code == 0, result.output
    cmd = commands[0]
    assert any(
        arg.startswith("--include-data-dir=") and "src=src" in arg for arg in cmd
    )


def test_build_fails_when_frontend_dist_missing(monkeypatch, tmp_path: Path) -> None:
    app_dir = tmp_path / "missing-ui"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "missing-ui"\nentry = "src-pywing/main.py"\n\n'
        '[build]\nfrontend_dist = "web"\n',
        encoding="utf-8",
    )
    result, commands = _run_build_on(
        monkeypatch, "linux", app_dir, "--skip-frontend"
    )
    assert result.exit_code != 0
    assert "frontend assets not found" in result.output
    assert "frontend_dist" in result.output
    assert commands == []


def test_build_skips_frontend_command_when_not_configured(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    monkeypatch.setattr("pywing.cli.sys.platform", "linux")
    commands = []
    monkeypatch.setattr(
        "pywing.cli.subprocess.run",
        lambda cmd, **kwargs: commands.append(cmd),
    )
    result = CliRunner().invoke(main, ["build", "--path", str(app_dir)])
    assert result.exit_code == 0, result.output
    assert "no before_build_command configured" in result.output
    assert len(commands) == 1


def test_before_dev_command_requires_dev_url(tmp_path: Path) -> None:
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "x"\nentry = "src-pywing/main.py"\n\n'
        '[build]\nbefore_dev_command = "npm run dev"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="requires dev_url"):
        load_project(tmp_path)


def test_build_includes_configured_plugin_modules(monkeypatch, tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + '\n[plugins]\nclipboard = true\ndialogs = false\n'
        + 'global_shortcut = true\n'
        + '[plugins.single_instance]\napp_id = "com.example.demo"\n',
        encoding="utf-8",
    )
    result, commands = _run_build_on(monkeypatch, "linux", app_dir)
    assert result.exit_code == 0, result.output
    cmd = commands[0]
    assert "--include-module=pywing.plugins.clipboard" in cmd
    assert "--include-module=pywing.plugins.global_shortcut" in cmd
    assert "--include-module=pywing.plugins.single_instance" in cmd
    assert "--include-module=pywing.plugins.dialogs" not in cmd
    assert "--include-module=pywing.plugins.notifications" not in cmd


def test_plugin_list_without_project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["plugin", "list", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert {item["name"] for item in data["builtins"]} == {
        "clipboard",
        "dialogs",
        "global_shortcut",
        "notifications",
        "single_instance",
    }
    assert data["project"] is None

    text = CliRunner().invoke(main, ["plugin", "list"])
    assert text.exit_code == 0
    assert "Built-in plugins:" in text.output
    assert "No pywing.toml found" in text.output


def test_plugin_list_project_status(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + "\n[plugins]\nclipboard = true\ndialogs = false\n"
        + '[plugins.single_instance]\napp_id = "com.example.app"\n'
        + '[plugins.my_plugin]\nfactory = "my_app.plugins:create"\nfoo = 1\n',
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        main, ["plugin", "list", "--path", str(app_dir), "--json"]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    rows = {row["name"]: row for row in data["project"]["plugins"]}
    assert rows["clipboard"]["enabled"] is True
    assert rows["dialogs"]["enabled"] is False
    assert rows["notifications"]["configured"] is False
    assert rows["single_instance"]["options"] == {"app_id": "com.example.app"}
    assert rows["my_plugin"]["kind"] == "custom"
    assert rows["my_plugin"]["factory"] == "my_app.plugins:create"
    assert rows["my_plugin"]["options"] == {"foo": 1}

    text = CliRunner().invoke(main, ["plugin", "list", "--path", str(app_dir)])
    assert text.exit_code == 0
    assert f"Project: {app_dir.resolve()}" in text.output
    assert "enabled (app_id=\"com.example.app\")" in text.output
    assert "custom" in text.output
    assert "factory=my_app.plugins:create" in text.output


def test_plugin_new_scaffolds_and_registers(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    runner = CliRunner()
    result = runner.invoke(
        main, ["plugin", "new", "my-tool", "--path", str(app_dir)]
    )
    assert result.exit_code == 0, result.output
    module_path = app_dir / "src-pywing" / "plugins" / "my_tool.py"
    assert module_path.is_file()
    assert (app_dir / "src-pywing" / "plugins" / "__init__.py").is_file()
    plugins_readme = app_dir / "src-pywing" / "plugins" / "README.md"
    assert plugins_readme.is_file()
    readme_text = plugins_readme.read_text(encoding="utf-8")
    assert "docs/plugins.md" in readme_text
    assert "[plugins.my_tool]" in readme_text
    text = module_path.read_text(encoding="utf-8")
    assert 'name = "my_tool"' in text
    assert "def create() -> Plugin" in text
    assert "docs/plugins.md" in text
    js_path = app_dir / "src" / "plugins" / "my_tool.js"
    assert js_path.is_file()
    js_text = js_path.read_text(encoding="utf-8")
    assert 'plugin:my_tool|ping' in js_text
    assert "export async function ping" in js_text
    assert "docs/plugins.md" in js_text

    project = load_project(app_dir)
    assert project.plugins == {
        "my_tool": {"factory": "plugins.my_tool:create"}
    }
    listed = runner.invoke(
        main, ["plugin", "list", "--path", str(app_dir), "--json"]
    )
    assert listed.exit_code == 0, listed.output
    rows = {row["name"]: row for row in json.loads(listed.output)["project"]["plugins"]}
    assert rows["my_tool"]["kind"] == "custom"
    assert rows["my_tool"]["factory"] == "plugins.my_tool:create"

    # Duplicate names / built-in names are rejected.
    dup = runner.invoke(main, ["plugin", "new", "my-tool", "--path", str(app_dir)])
    assert dup.exit_code != 0
    builtin = runner.invoke(main, ["plugin", "new", "dialogs", "--path", str(app_dir)])
    assert builtin.exit_code != 0
    assert "built-in" in builtin.output
    bad = runner.invoke(main, ["plugin", "new", "1bad", "--path", str(app_dir)])
    assert bad.exit_code != 0


def test_plugin_new_typescript_wrapper(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    (app_dir / "tsconfig.json").write_text("{}", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        main, ["plugin", "new", "my-tool", "--path", str(app_dir)]
    )
    assert result.exit_code == 0, result.output
    ts_path = app_dir / "src" / "plugins" / "my_tool.ts"
    assert ts_path.is_file()
    assert not (app_dir / "src" / "plugins" / "my_tool.js").exists()
    text = ts_path.read_text(encoding="utf-8")
    assert 'reference path="../pywing.d.ts"' in text
    assert "Promise<string>" in text
    assert 'window.pywing.invoke<string>("plugin:my_tool|ping"' in text
    assert "docs/plugins.md" in text

    dts_path = app_dir / "src" / "pywing.d.ts"
    assert dts_path.is_file()
    assert "interface PywingBridge" in dts_path.read_text(encoding="utf-8")

    # --js overrides the tsconfig auto-detection.
    js_result = runner.invoke(
        main, ["plugin", "new", "js-tool", "--path", str(app_dir), "--js"]
    )
    assert js_result.exit_code == 0, js_result.output
    assert (app_dir / "src" / "plugins" / "js_tool.js").is_file()
    assert not (app_dir / "src" / "plugins" / "js_tool.ts").exists()

    # --ts works even without tsconfig.json (e.g. a Vue/React TS project).
    other = _demo_project(tmp_path / "other", "onefile")
    forced = runner.invoke(
        main, ["plugin", "new", "typed", "--path", str(other), "--ts"]
    )
    assert forced.exit_code == 0, forced.output
    assert (other / "src" / "plugins" / "typed.ts").is_file()
    assert (other / "src" / "pywing.d.ts").is_file()


def test_plugin_new_keeps_existing_plugins_readme(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    plugins_dir = app_dir / "src-pywing" / "plugins"
    plugins_dir.mkdir(parents=True)
    readme = plugins_dir / "README.md"
    readme.write_text("custom readme\n", encoding="utf-8")
    result = CliRunner().invoke(
        main, ["plugin", "new", "my-tool", "--path", str(app_dir)]
    )
    assert result.exit_code == 0, result.output
    assert readme.read_text(encoding="utf-8") == "custom readme\n"


def test_plugin_new_package_scaffolds_distributable(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        main, ["plugin", "new", "my-tool", "--package", "--path", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output

    package = tmp_path / "pywing-plugin-my-tool"
    assert package.is_dir()
    assert (package / "README.md").is_file()
    assert (package / ".gitignore").is_file()
    assert (package / "pyproject.toml").is_file()
    module = package / "src" / "pywing_plugin_my_tool"
    init_py = module / "__init__.py"
    assert init_py.is_file()
    assert not (module / "frontend").exists()
    js_package = package / "js"
    assert (js_package / "package.json").is_file()
    assert (js_package / "tsconfig.json").is_file()
    frontend_ts = js_package / "src" / "index.ts"
    assert frontend_ts.is_file()

    metadata = tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["name"] == "pywing-plugin-my-tool"
    assert metadata["project"]["dependencies"] == ["pywing>=0.0.4"]
    assert metadata["project"]["entry-points"]["pywing.plugins"] == {
        "my_tool": "pywing_plugin_my_tool:create"
    }
    assert metadata["build-system"]["build-backend"] == "hatchling.build"

    init_text = init_py.read_text(encoding="utf-8")
    assert 'name = "my_tool"' in init_text
    assert "class MyToolPlugin(Plugin):" in init_text
    assert "def create() -> Plugin:" in init_text

    js_meta = json.loads((js_package / "package.json").read_text(encoding="utf-8"))
    assert js_meta["name"] == "pywing-plugin-my-tool"
    assert js_meta["types"] == "./dist/index.d.ts"
    assert js_meta["peerDependencies"]["@pywing/api"] == ">=0.0.4"
    assert js_meta["devDependencies"]["typescript"]
    assert js_meta["scripts"]["build"] == "tsc -p tsconfig.json"

    frontend_text = frontend_ts.read_text(encoding="utf-8")
    assert 'from "@pywing/api"' in frontend_text
    assert "plugin:my_tool|ping" in frontend_text
    assert "export function ping" in frontend_text
    assert "Promise<string>" in frontend_text

    readme = (package / "README.md").read_text(encoding="utf-8")
    assert "pip install -e ." in readme
    assert "my_tool = true" in readme
    assert "npm install pywing-plugin-my-tool" in readme
    assert "npm publish" in readme
    assert "@pywing/api" in readme

    assert "Created plugin package pywing-plugin-my-tool" in result.output
    assert "uv pip install -e ." in result.output
    assert "cd js && npm install && npm run build" in result.output
    assert "[plugins]" in result.output
    assert "my_tool = true" in result.output


def test_plugin_new_package_name_normalization(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "plugin",
            "new",
            "pywing-plugin-my-tool",
            "--package",
            "--path",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0, result.output
    package = tmp_path / "pywing-plugin-my-tool"
    frontend = package / "js" / "src" / "index.ts"
    assert frontend.is_file()
    text = frontend.read_text(encoding="utf-8")
    assert 'from "@pywing/api"' in text
    assert "plugin:my_tool|ping" in text


def test_plugin_new_package_rejects_conflicts(tmp_path: Path) -> None:
    runner = CliRunner()
    first = runner.invoke(
        main, ["plugin", "new", "my-tool", "--package", "--path", str(tmp_path)]
    )
    assert first.exit_code == 0, first.output
    dup = runner.invoke(
        main, ["plugin", "new", "my-tool", "--package", "--path", str(tmp_path)]
    )
    assert dup.exit_code != 0
    assert "already exists" in dup.output
    builtin = runner.invoke(
        main, ["plugin", "new", "dialogs", "--package", "--path", str(tmp_path)]
    )
    assert builtin.exit_code != 0
    assert "built-in" in builtin.output
    bad = runner.invoke(
        main, ["plugin", "new", "1bad", "--package", "--path", str(tmp_path)]
    )
    assert bad.exit_code != 0


def test_plugin_list_rejects_invalid_config(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8") + "\n[plugins]\nnope = true\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(main, ["plugin", "list", "--path", str(app_dir)])
    assert result.exit_code != 0
    assert "unknown plugin" in result.output


def test_package_plugin_config_resolves_for_list_and_build(
    monkeypatch, tmp_path: Path
) -> None:
    import importlib.metadata
    import sys
    import types
    from types import SimpleNamespace

    app_dir = _demo_project(tmp_path, "onefile")
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8") + "\n[plugins]\nexternal = true\n",
        encoding="utf-8",
    )
    module = types.ModuleType("pywing_plugin_external")
    module.create = lambda: object()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pywing_plugin_external", module)
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **kwargs: [
            SimpleNamespace(
                name="external", value="pywing_plugin_external:create"
            )
        ],
    )

    listed = CliRunner().invoke(
        main, ["plugin", "list", "--path", str(app_dir), "--json"]
    )
    assert listed.exit_code == 0, listed.output
    rows = {row["name"]: row for row in json.loads(listed.output)["project"]["plugins"]}
    assert rows["external"]["enabled"] is True
    assert rows["external"]["factory"] is None
    assert rows["external"]["module"] == "pywing_plugin_external"

    result, commands = _run_build_on(monkeypatch, "linux", app_dir)
    assert result.exit_code == 0, result.output
    assert "--include-module=pywing_plugin_external" in commands[0]


def test_linux_bundle_app_rejected(monkeypatch, tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path, "onefile")
    result, _ = _run_build_on(monkeypatch, "linux", app_dir, "--bundle", "app")
    assert result.exit_code != 0
    assert "--bundle app" in result.output
