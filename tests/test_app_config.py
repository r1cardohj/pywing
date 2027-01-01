from __future__ import annotations

from pathlib import Path

import pytest

from pywing import App
from pywing.project import DEFAULT_TOML, ConfigError, load_project


def _write_project(root: Path, *, title: str = "From Toml", width: int = 720, height: int = 480, url: str | None = None) -> None:
    (root / "src-pywing").mkdir(parents=True)
    (root / "src-pywing" / "main.py").write_text("# entry\n", encoding="utf-8")
    text = (
        DEFAULT_TOML.format(name=root.name, title=title)
        .replace("width = 960", f"width = {width}")
        .replace("height = 640", f"height = {height}")
    )
    if url is not None:
        text = text.replace('ui = "native"', f'ui = "web"\nurl = "{url}"')
    (root / "pywing.toml").write_text(text, encoding="utf-8")


def test_app_reads_window_fields_from_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    _write_project(tmp_path, title="Config App", width=800, height=500, url="pywing://localhost/app/")
    app = App(base_dir=tmp_path, url="pywing://localhost/app/")
    assert app.options.title == "Config App"
    assert app.options.width == 800
    assert app.options.height == 500
    assert app.options.url == "pywing://localhost/app/"


def test_app_kwargs_override_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    _write_project(tmp_path)
    app = App(
        title="Explicit",
        width=1024,
        height=768,
        url="about:blank",
        base_dir=tmp_path,
    )
    assert app.options.title == "Explicit"
    assert app.options.width == 1024
    assert app.options.height == 768
    assert app.options.url == "about:blank"


def test_app_defaults_without_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    monkeypatch.delenv("PYWING_PROJECT_ROOT", raising=False)
    from pywing.ui import Element
    from pywing.ui.view import NativeView

    app = App(base_dir=tmp_path)
    assert isinstance(app.content, NativeView)
    assert isinstance(app.content.build(), Element)
    assert app.options.title == "pywing"
    assert app.options.width == 960
    assert app.options.height == 640
    assert app.options.url == "about:blank"


def test_app_dev_url_env_beats_explicit_url(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    _write_project(tmp_path)
    app = App(url="pywing://localhost/", base_dir=tmp_path)
    assert app.options.url == "http://127.0.0.1:5173"


def test_app_reads_frontend_dist_from_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("# entry\n", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "static"\nentry = "src-pywing/main.py"\n\n'
        '[build]\nfrontend_dist = "web"\n',
        encoding="utf-8",
    )
    app = App(base_dir=tmp_path)
    assert app.frontend_dist == (tmp_path / "web").resolve()


def _write_minimal_project(root: Path, toml: str) -> Path:
    (root / "src-pywing").mkdir(parents=True)
    (root / "src-pywing" / "main.py").write_text("# entry\n", encoding="utf-8")
    (root / "pywing.toml").write_text(toml, encoding="utf-8")
    return root / "pywing.toml"


@pytest.mark.parametrize(
    ("toml", "match"),
    [
        ('[app]\nwidth = "wide"\n', r"\[app\]\.width must be an integer"),
        ('[app]\nwidth = 50\n', r"\[app\]\.width must be at least 100"),
        ('[app]\nheight = 20000\n', r"\[app\]\.height must be at most 10000"),
        ('[app]\nentry = 123\n', r"\[app\]\.entry must be a non-empty string"),
        ('[app]\nbundle_id = ""\n', r"\[app\]\.bundle_id must be a non-empty string"),
        ('[build]\ndev_url = "http://127.0.0.1:abc"\n', r"\[build\]\.dev_url port must be an integer"),
        ('[build]\ndev_url = "http://127.0.0.1:70000"\n', r"\[build\]\.dev_url port must be between 1 and 65535"),
        ('[build]\nbefore_dev_command = "npm run dev"\n', r"\[build\]\.before_dev_command requires dev_url"),
        ('[build]\nprecompile = "yes"\n', r"\[build\]\.precompile must be a boolean"),
        ('[build]\nfiles = ["../evil"]\n', r"\[build\]\.files pattern is unsafe"),
    ],
)
def test_load_project_rejects_invalid_config(tmp_path: Path, toml: str, match: str) -> None:
    path = _write_minimal_project(tmp_path, toml)
    with pytest.raises(ConfigError, match=match) as excinfo:
        load_project(tmp_path)
    assert str(path) in str(excinfo.value)


def test_load_project_rejects_invalid_toml_syntax(tmp_path: Path) -> None:
    path = _write_minimal_project(tmp_path, '[app\nname = "x"\n')
    with pytest.raises(ConfigError, match=r"\[file\] invalid TOML") as excinfo:
        load_project(tmp_path)
    assert str(path) in str(excinfo.value)


def test_load_project_rejects_non_table_sections(tmp_path: Path) -> None:
    path = _write_minimal_project(tmp_path, 'app = "not-a-table"\n')
    with pytest.raises(ConfigError, match=r"\[app\] must be a table") as excinfo:
        load_project(tmp_path)
    assert str(path) in str(excinfo.value)


def test_load_project_warns_on_unknown_core_fields(tmp_path: Path) -> None:
    _write_minimal_project(
        tmp_path,
        '[app]\ntitel = "Typo"\n\n[build]\nbogus_field = 1\n',
    )
    with pytest.warns(UserWarning) as warnings:
        load_project(tmp_path)
    messages = [str(item.message) for item in warnings]
    assert any('unknown field "titel"' in msg and 'did you mean "title"?' in msg for msg in messages)
    assert any('unknown field "bogus_field"' in msg for msg in messages)


def test_load_project_does_not_warn_on_plugin_options(tmp_path: Path) -> None:
    import warnings as warnings_module

    _write_minimal_project(
        tmp_path,
        '[plugins.single_instance]\napp_id = "com.example.app"\ncustom_option = 1\n',
    )
    with warnings_module.catch_warnings(record=True) as caught:
        warnings_module.simplefilter("always")
        load_project(tmp_path)
    assert not [item for item in caught if "unknown field" in str(item.message)]


def test_load_project_preserves_dev_url_normalization(tmp_path: Path) -> None:
    _write_minimal_project(
        tmp_path,
        '[build]\ndev_url = "http://127.0.0.1:5173/"\n',
    )
    project = load_project(tmp_path)
    assert project.dev_url == "http://127.0.0.1:5173"
    assert project.dev_host == "127.0.0.1"
    assert project.dev_port == 5173


def test_window_material_option(tmp_path: Path) -> None:
    from pywing.window import WindowOptions

    app = App(material="glass", base_dir=tmp_path)
    assert app.options.material == "glass"
    default_app = App(base_dir=tmp_path)
    assert default_app.options.material is None
    assert WindowOptions(material="glass-clear").material == "glass-clear"


def test_mac_host_window_controller_set_material(monkeypatch) -> None:
    from pywing.host.mac_window_ops import MacHostWindowController

    calls: list[tuple] = []

    def fake_set_material(host_ptr, value):
        calls.append((host_ptr, value))
        return 0

    class FakeDll:
        pn_host_window_set_material = staticmethod(fake_set_material)

    controller = MacHostWindowController(101, host_ptr=202, dll=FakeDll())
    monkeypatch.setattr(controller, "_is_alive", lambda hwnd: hwnd == 101)
    controller.set_material("glass")
    assert calls[-1] == (202, b"glass")
    assert controller.window_states[101]["material"] == "glass"

    controller.set_material(None)
    assert calls[-1] == (202, b"none")
    assert controller.window_states[101]["material"] is None

    with pytest.raises(ValueError, match="unsupported window material"):
        controller.set_material("mirror")


def test_win_host_window_controller_set_material(monkeypatch) -> None:
    from pywing.host.window_ops import HostWindowController

    calls: list[tuple] = []

    def fake_set_material(host_ptr, value):
        calls.append((host_ptr, value))
        return 0

    class FakeDll:
        pn_host_window_set_material = staticmethod(fake_set_material)

    monkeypatch.setattr("pywing.host.window_ops.sys.platform", "win32")
    controller = HostWindowController(101, host_ptr=202, dll=FakeDll())
    monkeypatch.setattr(controller, "_is_alive", lambda hwnd: hwnd == 101)
    controller.set_material("glass")
    assert calls[-1] == (202, b"glass")
    assert controller.window_states[101]["material"] == "glass"

    controller.set_material(None)
    assert calls[-1] == (202, b"none")
    assert controller.window_states[101]["material"] is None

    with pytest.raises(ValueError, match="unsupported window material"):
        controller.set_material("mirror")


def test_missing_material_abi_is_noop(monkeypatch) -> None:
    from pywing.host.window_ops import HostWindowController

    controller = HostWindowController(101, host_ptr=202, dll=object())
    monkeypatch.setattr(controller, "_is_alive", lambda hwnd: hwnd == 101)
    controller.set_material("glass")
    assert controller.window_states[101]["material"] == "glass"


def test_app_reads_material_from_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    _write_project(tmp_path)
    toml_path = tmp_path / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            'ui = "native"', 'ui = "native"\nmaterial = "glass"'
        ),
        encoding="utf-8",
    )
    assert App(base_dir=tmp_path).options.material == "glass"
    assert App(base_dir=tmp_path, material="vibrancy").options.material == "vibrancy"
