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
    assert (app_dir / "src" / "main.ts").is_file()
    assert not (app_dir / "src" / "main.js").exists()
    assert (app_dir / "tsconfig.json").is_file()
    assert (app_dir / "src" / "vite-env.d.ts").is_file()
    assert (app_dir / "src" / "generated" / "pywing.ts").is_file()
    assert (app_dir / "src" / "style.css").is_file()
    assert (app_dir / "src" / "assets" / "mascot.png").is_file()
    assert (app_dir / "src" / "assets" / "logo.svg").is_file()
    assert not (app_dir / "src" / "pywing.d.ts").exists()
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
    py_version = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]["version"]
    assert f'"@pywing/api": "{py_version}"' in pkg
    assert '"typescript"' in pkg and '"typecheck"' in pkg
    assert "/src/main.ts" in (app_dir / "index.html").read_text(encoding="utf-8")
    main_ts = (app_dir / "src" / "main.ts").read_text(encoding="utf-8")
    assert 'from "@pywing/api"' in main_ts
    assert 'from "./generated/pywing"' in main_ts
    assert "api.greet(" in main_ts
    assert "api.streamGreet(" in main_ts
    assert "api.streamTokens(" in main_ts
    assert "streamTokens" in (app_dir / "src" / "generated" / "pywing.ts").read_text(encoding="utf-8")
    assert "events.greetProgress.on(" in main_ts
    assert "mascot.png" in main_ts
    check_types = runner.invoke(main, ["types", "--path", str(app_dir), "--check"])
    assert check_types.exit_code == 0, check_types.output
    assert "async def stream_greet" in main_text
    assert "def app_info" in main_text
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
    assert "doctor" in result.output

    init_help = runner.invoke(main, ["init", "--help"])
    assert init_help.exit_code == 0
    assert "current directory" in init_help.output.lower()
    assert "toml-only" not in init_help.output
    assert "--force" not in init_help.output

    doctor_help = runner.invoke(main, ["doctor", "--help"])
    assert doctor_help.exit_code == 0
    assert "diagnose" in doctor_help.output.lower()
    assert "--json" in doctor_help.output


def _assert_scaffolded_app(
    app_dir: Path,
    *,
    name: str,
    title: str | None = None,
    use_ts: bool = True,
) -> None:
    expected_title = title if title is not None else name
    assert (app_dir / "pywing.toml").is_file()
    assert (app_dir / "package.json").is_file()
    assert (app_dir / "vite.config.js").is_file()
    assert (app_dir / "index.html").is_file()
    assert (app_dir / "src" / ("main.ts" if use_ts else "main.js")).is_file()
    assert (app_dir / "tsconfig.json").exists() is use_ts
    assert (app_dir / "src" / "style.css").is_file()
    assert (app_dir / "src" / "assets" / "mascot.png").is_file()
    assert (app_dir / "src" / "assets" / "logo.svg").is_file()
    assert not (app_dir / "src" / "pywing.d.ts").exists()
    assert (app_dir / "src-pywing" / "main.py").is_file()
    assert not (app_dir / "src_pywing").exists()
    assert (app_dir / ".agents/skills/pywing-skills/SKILL.md").is_file()
    assert (app_dir / ".agents/skills/pywing-skills/agents/openai.yaml").is_file()
    assert (app_dir / ".claude/skills/pywing-skills/SKILL.md").is_file()
    assert not (app_dir / "AGENTS.md").exists()

    pkg = (app_dir / "package.json").read_text(encoding="utf-8")
    assert name in pkg
    assert "__PYWING_NAME__" not in pkg

    index = (app_dir / "index.html").read_text(encoding="utf-8")
    assert expected_title in index
    assert "__PYWING_TITLE__" not in index
    assert "__PYWING_ENTRY__" not in index
    assert ("/src/main.ts" if use_ts else "/src/main.js") in index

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
    app_dir = tmp_path / "has-src-ts"
    (app_dir / "src").mkdir(parents=True)
    (app_dir / "src" / "main.ts").write_text("// mine\n", encoding="utf-8")
    monkeypatch.chdir(app_dir)

    result = CliRunner().invoke(main, ["init"])
    assert result.exit_code != 0
    assert "src/main.ts" in result.output
    assert (app_dir / "src" / "main.ts").read_text(encoding="utf-8") == "// mine\n"

    js_dir = tmp_path / "has-src-js"
    (js_dir / "src").mkdir(parents=True)
    (js_dir / "src" / "main.js").write_text("// mine js\n", encoding="utf-8")
    monkeypatch.chdir(js_dir)
    js_result = CliRunner().invoke(main, ["init", "--js"])
    assert js_result.exit_code != 0
    assert "src/main.js" in js_result.output


def test_pywing_new_and_init_js_option(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()
    res = runner.invoke(main, ["new", "js-app", "--path", str(tmp_path), "--js"])
    assert res.exit_code == 0, res.output
    js_dir = tmp_path / "js-app"
    _assert_scaffolded_app(js_dir, name="js-app", use_ts=False)
    pkg = json.loads((js_dir / "package.json").read_text(encoding="utf-8"))
    assert "typescript" not in pkg["devDependencies"]
    assert "typecheck" not in pkg["scripts"]
    assert not (js_dir / "src" / "generated" / "pywing.ts").exists()
    # Shared backend is typed, so pyw types can also be run later on a JS app.
    types_res = runner.invoke(main, ["types", "--path", str(js_dir)])
    assert types_res.exit_code == 0, types_res.output
    assert (js_dir / "src" / "generated" / "pywing.ts").is_file()

    ts_dir = tmp_path / "explicit-ts"
    ts_dir.mkdir()
    monkeypatch.chdir(ts_dir)
    init_ts = runner.invoke(main, ["init", "--ts", "--name", "ts-named"])
    assert init_ts.exit_code == 0, init_ts.output
    _assert_scaffolded_app(ts_dir, name="ts-named", use_ts=True)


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


@pytest.mark.parametrize("platform_name", ["darwin", "win32"])
def test_dev_uses_native_cpp_host_on_macos_and_windows(
    tmp_path: Path, monkeypatch, platform_name: str
) -> None:
    import pywing.devserver as devserver
    import pywing.host.launcher as host_launcher

    project_dir = _demo_project(tmp_path)
    calls: list[dict[str, object]] = []

    def fake_run_native_dev(project, *, reload, log=None, on_python_change=None):
        calls.append({"root": project.root, "reload": reload})

    monkeypatch.setattr("sys.platform", platform_name)
    monkeypatch.setattr(host_launcher, "run_native_dev", fake_run_native_dev)
    monkeypatch.setattr(
        devserver,
        "run_with_reload",
        lambda *a, **kw: pytest.fail("native host mode must not use run_with_reload"),
    )
    result = CliRunner().invoke(main, ["dev", "--path", str(project_dir), "--no-types"])
    assert result.exit_code == 0, result.output
    assert calls == [{"root": project_dir.resolve(), "reload": True}]


def _demo_project(tmp_path: Path) -> Path:
    app_dir = tmp_path / "demo"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "dist-frontend").mkdir()
    (app_dir / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (app_dir / "dist-frontend" / "index.html").write_text("", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "demo"\nentry = "src-pywing/main.py"\n'
        'title = "Demo"\n\n[build]\noutput = "dist"\n',
        encoding="utf-8",
    )
    return app_dir


def _append_build_options(app_dir: Path, extra: str) -> None:
    toml_path = app_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8") + extra, encoding="utf-8"
    )


def _stub_build_fast(monkeypatch, *, platform: str = "darwin"):
    monkeypatch.setattr("pywing.cli.sys.platform", platform)
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append({"project": project, **kwargs})
        bundle = project.output_dir / f"{project.name}-fast"
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / "marker.bin").write_bytes(b"x" * 1024)
        return bundle

    monkeypatch.setattr("pywing.fastbuild.build_fast", fake_build)
    return calls


def test_build_defaults_to_fastbuild(monkeypatch, tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path)
    calls = _stub_build_fast(monkeypatch, platform="linux")
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend"]
    )
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert calls[0]["bundle_format"] == "dir"
    assert calls[0]["no_sign"] is False
    assert "Built" in result.output


def test_cli_bundle_overrides_configured_bundle(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path)
    _append_build_options(app_dir, 'bundle = "app"\n')
    calls = _stub_build_fast(monkeypatch, platform="darwin")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(app_dir), "--skip-frontend", "--bundle", "dir"],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == "dir"


def test_configured_macos_bundle_rejected_off_macos(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path)
    _append_build_options(app_dir, 'bundle = "app"\n')
    _stub_build_fast(monkeypatch, platform="linux")
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend"]
    )
    assert result.exit_code != 0
    assert '[build].bundle = "app" is only supported on macOS' in result.output


@pytest.mark.parametrize("bundle_format", ["app", "dmg", "zip"])
def test_bundle_rejected_off_macos(
    monkeypatch, tmp_path: Path, bundle_format: str
) -> None:
    app_dir = _demo_project(tmp_path)
    _stub_build_fast(monkeypatch, platform="linux")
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


def test_removed_nuitka_flags(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path)
    for flag in ("--fast", "--mode", "--full-package", "--app", "--nuitka"):
        result = CliRunner().invoke(
            main, ["build", "--path", str(app_dir), "--skip-frontend", flag]
        )
        assert result.exit_code != 0
        assert "No such option" in result.output or "Got unexpected" in result.output


def test_build_fails_when_frontend_dist_missing(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = tmp_path / "missing-ui"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "missing-ui"\nentry = "src-pywing/main.py"\n\n'
        '[build]\nfrontend_dist = "web"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("pywing.cli.sys.platform", "linux")
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend"]
    )
    assert result.exit_code != 0
    assert "frontend assets not found" in result.output
    assert "frontend_dist" in result.output


def test_build_skips_frontend_command_when_not_configured(
    monkeypatch, tmp_path: Path
) -> None:
    app_dir = _demo_project(tmp_path)
    calls = _stub_build_fast(monkeypatch, platform="linux")
    result = CliRunner().invoke(main, ["build", "--path", str(app_dir)])
    assert result.exit_code == 0, result.output
    assert "no before_build_command configured" in result.output
    assert len(calls) == 1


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



def test_plugin_list_without_project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["plugin", "list", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert {item["name"] for item in data["builtins"]} == {
        "clipboard",
        "dialogs",
        "fs",
        "global_shortcut",
        "notifications",
        "single_instance",
        "sqlite",
        "updater",
    }
    assert data["project"] is None

    text = CliRunner().invoke(main, ["plugin", "list"])
    assert text.exit_code == 0
    assert "Built-in plugins:" in text.output
    assert "No pywing.toml found" in text.output


def test_plugin_list_project_status(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path)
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
    app_dir = _demo_project(tmp_path)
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
    assert "docs/api.md" in readme_text
    assert "[plugins.my_tool]" in readme_text
    text = module_path.read_text(encoding="utf-8")
    assert 'name = "my_tool"' in text
    assert "def create() -> Plugin" in text
    assert "docs/api.md" in text
    js_path = app_dir / "src" / "plugins" / "my_tool.js"
    assert js_path.is_file()
    js_text = js_path.read_text(encoding="utf-8")
    assert 'plugin:my_tool|ping' in js_text
    assert "export async function ping" in js_text
    assert "docs/api.md" in js_text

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
    app_dir = _demo_project(tmp_path)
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
    assert "pywing.d.ts" not in text
    assert 'from "@pywing/api"' in text
    assert "Promise<string>" in text
    assert 'invoke<string>("plugin:my_tool|ping"' in text
    assert "docs/api.md" in text
    assert not (app_dir / "src" / "pywing.d.ts").exists()

    # --js overrides the tsconfig auto-detection.
    js_result = runner.invoke(
        main, ["plugin", "new", "js-tool", "--path", str(app_dir), "--js"]
    )
    assert js_result.exit_code == 0, js_result.output
    assert (app_dir / "src" / "plugins" / "js_tool.js").is_file()
    assert not (app_dir / "src" / "plugins" / "js_tool.ts").exists()

    # --ts works even without tsconfig.json (e.g. a Vue/React TS project).
    other = _demo_project(tmp_path / "other")
    forced = runner.invoke(
        main, ["plugin", "new", "typed", "--path", str(other), "--ts"]
    )
    assert forced.exit_code == 0, forced.output
    typed = (other / "src" / "plugins" / "typed.ts").read_text(encoding="utf-8")
    assert 'from "@pywing/api"' in typed
    assert not (other / "src" / "pywing.d.ts").exists()


def test_plugin_new_keeps_existing_plugins_readme(tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path)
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
    assert metadata["project"]["dependencies"] == ["pywing>=0.1.0,<0.2"]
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
    assert js_meta["peerDependencies"]["@pywing/api"] == ">=0.1.0"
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
    app_dir = _demo_project(tmp_path)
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

    app_dir = _demo_project(tmp_path)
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

    calls = _stub_build_fast(monkeypatch, platform="linux")
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_dir), "--skip-frontend"]
    )
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert calls[0]["project"].plugins.get("external") is True


def test_linux_bundle_app_rejected(monkeypatch, tmp_path: Path) -> None:
    app_dir = _demo_project(tmp_path)
    _stub_build_fast(monkeypatch, platform="linux")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(app_dir), "--skip-frontend", "--bundle", "app"],
    )
    assert result.exit_code != 0
    assert "--bundle app" in result.output
