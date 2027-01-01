from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path

import pytest

from pywing import App
from pywing import events as pywing_events
from pywing.platforms.capabilities import NotSupportedError, PlatformServices
from pywing.plugins.base import Plugin, PluginContext, PluginManager
from pywing.plugins.clipboard import clipboard
from pywing.plugins.dialogs import dialogs
from pywing.plugins.notifications import notifications
from pywing.plugins.single_instance import single_instance
from pywing.window_api import reset_window_controller


class _RecorderPlugin(Plugin):
    def __init__(self, name: str, *, startup: bool | None = True) -> None:
        super().__init__()
        self.name = name
        self.startup_result = startup
        self.events: list[tuple] = []

    def ping(self, value: str = "") -> str:
        return f"{self.name}:{value}"

    def on_startup(self, ctx: PluginContext):
        self.events.append(("startup", ctx.base_dir))
        super().on_startup(ctx)
        return self.startup_result

    def on_window_ready(self, window_id: int) -> None:
        self.events.append(("window_ready", window_id))

    def on_shutdown(self) -> None:
        self.events.append(("shutdown",))


def _ctx(tmp_path: Path, services: PlatformServices | None = None) -> PluginContext:
    app = App(base_dir=tmp_path)
    return PluginContext(
        app=app,
        base_dir=tmp_path,
        services=services or PlatformServices(),
    )


def _startup(manager: PluginManager, tmp_path: Path, services: PlatformServices | None = None) -> bool:
    return manager.startup(
        app=App(base_dir=tmp_path),
        base_dir=tmp_path,
        services=services or PlatformServices(),
    )


def test_plugins_package_only_imports_requested_plugins() -> None:
    """Importing App or one plugin must not eagerly load the other plugins.

    This keeps packaging import-driven: unused built-in plugins stay out of
    packaged apps.
    """
    builtins = {
        "pywing.plugins.clipboard",
        "pywing.plugins.dialogs",
        "pywing.plugins.notifications",
        "pywing.plugins.single_instance",
    }

    def loaded_after(statement: str) -> set[str]:
        code = (
            "import sys\n"
            f"{statement}\n"
            "print(','.join(sorted(m for m in sys.modules if m.startswith('pywing.plugins.'))))"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
        )
        return set(filter(None, result.stdout.strip().split(",")))

    assert builtins.isdisjoint(loaded_after("import pywing.app"))
    loaded = loaded_after("import pywing.plugins.clipboard")
    assert loaded == {"pywing.plugins.base", "pywing.plugins.clipboard"}

    assert loaded_after("from pywing.plugins.dialogs import dialogs").issuperset(
        {"pywing.plugins.dialogs"}
    )


def test_plugin_manager_startup_and_lifecycle(tmp_path: Path) -> None:
    alpha = _RecorderPlugin("alpha")
    beta = _RecorderPlugin("beta")
    manager = PluginManager([alpha, beta])
    services = PlatformServices()
    app = App(base_dir=tmp_path)

    assert manager.startup(app=app, base_dir=tmp_path, services=services) is True
    assert alpha.events == [("startup", tmp_path)]
    assert beta.events == [("startup", tmp_path)]
    assert alpha.services is services
    assert alpha.ping("x") == "alpha:x"

    manager.window_ready(3)
    assert alpha.events[-1] == ("window_ready", 3)
    manager.shutdown()
    manager.shutdown()  # idempotent
    assert alpha.events[-1] == ("shutdown",)

    with pytest.raises(RuntimeError, match="after App.run"):
        manager.add(_RecorderPlugin("gamma"))


def test_plugin_manager_rejects_bad_or_duplicate_names() -> None:
    manager = PluginManager()
    with pytest.raises(ValueError, match="non-empty"):
        manager.add(_RecorderPlugin(""))
    with pytest.raises(ValueError, match="must not contain"):
        manager.add(_RecorderPlugin("bad|name"))
    with pytest.raises(ValueError, match="must not contain"):
        manager.add(_RecorderPlugin("bad:name"))
    manager.add(_RecorderPlugin("dup"))
    with pytest.raises(ValueError, match="already registered"):
        manager.add(_RecorderPlugin("dup"))


def test_plugin_context_fields_and_base_contract(tmp_path: Path) -> None:
    app = App(base_dir=tmp_path)
    services = PlatformServices()
    ctx = PluginContext(app=app, base_dir=tmp_path, services=services)
    assert ctx.app is app
    assert ctx.base_dir == tmp_path
    assert ctx.services is services

    plugin = _RecorderPlugin("ctx")
    with pytest.raises(RuntimeError, match="not started"):
        _ = plugin.services
    assert plugin.on_startup(ctx) is True
    assert plugin.services is services
    assert not hasattr(PluginManager, "install_commands")


def test_load_configured_plugins_builtins_and_options() -> None:
    from pywing.plugins.config import load_configured_plugins, plugin_import_targets

    config = {
        "dialogs": True,
        "clipboard": {"enabled": True},
        "notifications": False,
        "single_instance": {"app_id": "com.example.cfg", "activate": False},
    }
    plugins = load_configured_plugins(config)
    assert [plugin.name for plugin in plugins] == [
        "dialogs",
        "clipboard",
        "single_instance",
    ]
    assert plugins[2].app_id == "com.example.cfg"
    assert plugins[2]._activate is False

    assert plugin_import_targets(config) == [
        "pywing.plugins.dialogs",
        "pywing.plugins.clipboard",
        "pywing.plugins.single_instance",
    ]
    assert load_configured_plugins({"dialogs": {"enabled": False}}) == []


def test_load_configured_plugins_custom_factory(monkeypatch) -> None:
    from pywing.plugins.config import load_configured_plugins, plugin_import_targets

    module = types.ModuleType("my_custom_plugin")

    class Custom(Plugin):
        name = "custom"

        def __init__(self, label: str = "") -> None:
            super().__init__()
            self.label = label

    module.create = lambda label="": Custom(label)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "my_custom_plugin", module)

    config = {"custom": {"factory": "my_custom_plugin:create", "label": "hi"}}
    plugins = load_configured_plugins(config)
    assert isinstance(plugins[0], Custom)
    assert plugins[0].label == "hi"
    assert plugin_import_targets(config) == ["my_custom_plugin"]


def test_load_configured_plugins_rejects_bad_config() -> None:
    from pywing.plugins.config import load_configured_plugins

    with pytest.raises(ValueError, match="unknown plugin"):
        load_configured_plugins({"nope": True})
    with pytest.raises(ValueError, match="module:attribute"):
        load_configured_plugins({"x": {"factory": "bad"}})
    with pytest.raises(ValueError, match="must be true, false, or a table"):
        load_configured_plugins({"dialogs": "yes"})


def test_load_configured_plugins_resolves_installed_package_entry_point(
    monkeypatch,
) -> None:
    import importlib.metadata
    from types import SimpleNamespace

    from pywing.plugins.config import (
        load_configured_plugins,
        plugin_import_targets,
        plugin_overview,
    )

    module = types.ModuleType("pywing_plugin_external")

    class External(Plugin):
        name = "external"

        def __init__(self, label: str = "") -> None:
            super().__init__()
            self.label = label

    module.create = lambda label="": External(label)  # type: ignore[attr-defined]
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

    assert load_configured_plugins({"external": True})[0].name == "external"
    plugin = load_configured_plugins({"external": {"label": "hi"}})[0]
    assert plugin.label == "hi"
    assert plugin_import_targets({"external": True}) == ["pywing_plugin_external"]

    rows = plugin_overview({"external": {"label": "hi"}})
    row = next(item for item in rows if item["name"] == "external")
    assert row["kind"] == "custom"
    assert row["enabled"] is True
    assert row["module"] == "pywing_plugin_external"
    assert row["options"] == {"label": "hi"}
    assert row["factory"] is None

    assert load_configured_plugins({"external": False}) == []
    assert plugin_import_targets({"external": False}) == []


@pytest.mark.parametrize(
    "requirements",
    [["pywing>=0.2.0,<0.3"], ["some-other-dependency>=1"]],
)
def test_package_plugin_accepts_compatible_or_missing_pywing_declaration(
    monkeypatch, requirements: list[str]
) -> None:
    import importlib.metadata
    from types import SimpleNamespace

    from pywing.plugins.config import (
        load_configured_plugins,
        plugin_import_targets,
        plugin_overview,
    )

    module = types.ModuleType("pywing_plugin_versioned")

    class Versioned(Plugin):
        name = "versioned"

    module.create = lambda: Versioned()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    dist = SimpleNamespace(
        requires=requirements,
        metadata={"Name": "pywing-plugin-versioned"},
    )
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **kwargs: [
            SimpleNamespace(
                name="versioned",
                value="pywing_plugin_versioned:create",
                dist=dist,
            )
        ],
    )

    assert load_configured_plugins({"versioned": True})[0].name == "versioned"
    assert plugin_import_targets({"versioned": True}) == [
        "pywing_plugin_versioned"
    ]
    row = next(item for item in plugin_overview({"versioned": True}) if item["name"] == "versioned")
    assert row["resolution"] == "entry_point"


@pytest.mark.parametrize("declaration", ["pywing>=99", "pywing???"])
def test_package_plugin_rejects_invalid_or_incompatible_pywing_declaration(
    monkeypatch, declaration: str
) -> None:
    import importlib.metadata
    from types import SimpleNamespace

    from pywing.plugins.config import (
        PluginCompatibilityError,
        load_configured_plugins,
        plugin_import_targets,
        plugin_overview,
    )

    dist = SimpleNamespace(
        requires=[declaration], metadata={"Name": "pywing-plugin-versioned"}
    )
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **kwargs: [
            SimpleNamespace(
                name="versioned",
                value="pywing_plugin_versioned:create",
                dist=dist,
            )
        ],
    )

    for resolve in (load_configured_plugins, plugin_import_targets, plugin_overview):
        with pytest.raises(PluginCompatibilityError) as excinfo:
            resolve({"versioned": True})
        assert "versioned" in str(excinfo.value)


def test_plugin_factory_failures_have_a_distinct_error(monkeypatch) -> None:
    from pywing.plugins.config import PluginFactoryError, load_configured_plugins

    with pytest.raises(PluginFactoryError, match="could not be imported"):
        load_configured_plugins(
            {"broken": {"factory": "missing_plugin_factory_module:create"}}
        )

    module = types.ModuleType("broken_plugin_factory")

    def create() -> object:
        raise RuntimeError("factory boom")

    module.create = create  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    with pytest.raises(PluginFactoryError, match="factory boom"):
        load_configured_plugins({"broken": {"factory": "broken_plugin_factory:create"}})

    module.create = lambda: object()  # type: ignore[attr-defined]
    with pytest.raises(PluginFactoryError, match="must return a Plugin instance"):
        load_configured_plugins({"broken": {"factory": "broken_plugin_factory:create"}})


def test_plugin_unsupported_platform_keeps_capability_error(monkeypatch) -> None:
    from pywing.plugins.config import load_configured_plugins

    module = types.ModuleType("unsupported_plugin_factory")

    def create() -> object:
        raise NotSupportedError("Wayland is not available")

    module.create = create  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    with pytest.raises(NotSupportedError, match="not supported on") as excinfo:
        load_configured_plugins(
            {"unsupported": {"factory": "unsupported_plugin_factory:create"}}
        )
    assert "Wayland" in str(excinfo.value)


def test_load_configured_plugins_uses_convention_without_entry_points(
    monkeypatch, tmp_path: Path
) -> None:
    import importlib.metadata

    from pywing.plugins.config import (
        load_configured_plugins,
        plugin_import_targets,
        plugin_overview,
    )

    package = tmp_path / "pywing_plugin_convcheck"
    package.mkdir()
    (package / "__init__.py").write_text(
        "from pywing.plugins.base import Plugin\n"
        "class ConvPlugin(Plugin):\n"
        '    name = "convcheck"\n'
        "def create() -> Plugin:\n"
        "    return ConvPlugin()\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda **kwargs: [])

    plugins = load_configured_plugins({"convcheck": True})
    assert [plugin.name for plugin in plugins] == ["convcheck"]
    assert plugin_import_targets({"convcheck": True}) == [
        "pywing_plugin_convcheck"
    ]
    row = next(
        item for item in plugin_overview({"convcheck": True})
        if item["name"] == "convcheck"
    )
    assert row["resolution"] == "convention"


def test_load_configured_plugins_reports_missing_package_plugin() -> None:
    from pywing.plugins.config import (
        PluginNotFoundError,
        load_configured_plugins,
        plugin_import_targets,
    )

    with pytest.raises(PluginNotFoundError, match="not installed") as excinfo:
        load_configured_plugins({"definitely_missing_pkg": True})
    message = str(excinfo.value)
    assert "unknown plugin" in message
    assert "pywing.plugins" in message
    assert "pywing-plugin-definitely-missing-pkg" in message
    with pytest.raises(PluginNotFoundError, match="not installed"):
        plugin_import_targets({"definitely_missing_pkg": True})
    with pytest.raises(ValueError, match="must be true, false, or a table"):
        load_configured_plugins({"dialogs": "yes"})
    with pytest.raises(ValueError, match="enabled must be a boolean"):
        load_configured_plugins({"dialogs": {"enabled": "yes"}})
    with pytest.raises(TypeError, match="invalid options"):
        load_configured_plugins({"dialogs": {"unknown_option": 1}})


def test_resolved_package_with_missing_module_is_not_a_factory_error(monkeypatch) -> None:
    import importlib.metadata
    from types import SimpleNamespace

    from pywing.plugins.config import PluginNotFoundError, load_configured_plugins

    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda **kwargs: [
            SimpleNamespace(name="ghost", value="missing_ghost_plugin:create")
        ],
    )
    with pytest.raises(PluginNotFoundError, match="resolved to") as excinfo:
        load_configured_plugins({"ghost": True})
    assert "Reinstall" in str(excinfo.value)


def test_app_loads_plugins_from_config(tmp_path: Path) -> None:
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "cfg"\nentry = "src-pywing/main.py"\ntitle = "Cfg"\n'
        "\n[plugins]\nclipboard = true\nnotifications = false\n",
        encoding="utf-8",
    )
    app = App(base_dir=tmp_path, title="Explicit", width=400, height=300)
    assert [plugin.name for plugin in app.plugins.plugins] == ["clipboard"]

    combined = App(
        base_dir=tmp_path,
        title="Explicit",
        width=400,
        height=300,
        plugins=[dialogs()],
    )
    assert [plugin.name for plugin in combined.plugins.plugins] == [
        "clipboard",
        "dialogs",
    ]


def test_plugin_startup_abort_and_shutdown_order(tmp_path: Path) -> None:
    first = _RecorderPlugin("first")
    aborting = _RecorderPlugin("second", startup=False)
    third = _RecorderPlugin("third")
    manager = PluginManager([first, aborting, third])
    ctx = _ctx(tmp_path)

    assert manager.startup(
        app=ctx.app, base_dir=ctx.base_dir, services=ctx.services
    ) is False
    assert third.events == []
    manager.shutdown()
    manager.shutdown()  # idempotent
    assert [event[0] for event in first.events] == ["startup", "shutdown"]
    assert [event[0] for event in aborting.events] == ["startup", "shutdown"]
    assert third.events == []


def test_window_ready_and_shutdown_errors_are_isolated(tmp_path: Path) -> None:
    class Bad(Plugin):
        name = "bad"

        def on_window_ready(self, window_id: int) -> None:
            raise RuntimeError("boom")

        def on_shutdown(self) -> None:
            raise RuntimeError("cleanup boom")

    good = _RecorderPlugin("good")
    manager = PluginManager([Bad(), good])
    ctx = _ctx(tmp_path)
    manager.startup(
        app=ctx.app, base_dir=ctx.base_dir, services=ctx.services
    )
    manager.window_ready(7)
    assert good.events[-1] == ("window_ready", 7)
    manager.shutdown()
    assert good.events[-1] == ("shutdown",)


def test_app_plugins_registration_and_run(monkeypatch, tmp_path: Path) -> None:
    plugin = _RecorderPlugin("demo")
    app = App(base_dir=tmp_path, plugins=[plugin])
    app.register_plugin(_RecorderPlugin("extra"))
    ran: list[bool] = []

    class FakeHost:
        def __init__(self, app) -> None:
            self.app = app

        def run(self) -> None:
            assert [p.name for p in self.app.plugins.plugins] == ["demo", "extra"]
            assert self.app.plugins.startup(
                app=self.app,
                base_dir=self.app.base_dir,
                services=PlatformServices(),
            )
            self.app.plugins.window_ready(1)
            self.app.plugins.shutdown()
            ran.append(True)

    monkeypatch.setattr("sys.platform", "linux")
    app.run(host_factory=lambda app: FakeHost(app))
    assert ran == [True]
    assert plugin.events == [("startup", tmp_path), ("window_ready", 1), ("shutdown",)]
    assert app._pywing_host_prepared is True


# ---------------------------------------------------------------------------
# Built-in plugins with fake platform services
# ---------------------------------------------------------------------------


class FakeDialogs:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def open_file(self, **kwargs):
        self.calls.append(("open_file", kwargs))
        return "/tmp/a.txt"

    def open_files(self, **kwargs):
        self.calls.append(("open_files", kwargs))
        return ["/tmp/a.txt", "/tmp/b.txt"]

    def save_file(self, **kwargs):
        self.calls.append(("save_file", kwargs))
        return "/tmp/out.txt"

    def pick_directory(self, **kwargs):
        self.calls.append(("pick_directory", kwargs))
        return "/tmp/dir"


class FakeClipboard:
    def __init__(self) -> None:
        self.value = ""

    def read_text(self) -> str:
        return self.value

    def write_text(self, text: str) -> None:
        self.value = text


class FakeNotifications:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, title: str, body: str = "") -> None:
        self.sent.append((title, body))


class FakeSingleInstance:
    def __init__(self, primary: bool = True) -> None:
        self.primary = primary
        self.acquired: list[tuple[str, object]] = []
        self.released = 0

    def acquire(self, app_id: str, callback) -> bool:
        self.acquired.append((app_id, callback))
        return self.primary

    def release(self) -> None:
        self.released += 1


def _started_plugin(plugin: Plugin, services: PlatformServices, tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, services)
    assert plugin.on_startup(ctx) is not False


def test_dialogs_plugin_delegates_and_normalizes_filters(tmp_path: Path) -> None:
    service = FakeDialogs()
    plugin = dialogs()
    _started_plugin(plugin, PlatformServices(dialogs=service), tmp_path)

    assert plugin.open_file(
        window=5,
        title="Open",
        default_path="/tmp",
        filters=[{"name": "Text", "extensions": ["*.txt", "md"]}],
    ) == "/tmp/a.txt"
    assert service.calls[0] == (
        "open_file",
        {
            "window": 5,
            "title": "Open",
            "default_path": "/tmp",
            "filters": [{"name": "Text", "extensions": ["txt", "md"]}],
        },
    )
    assert plugin.open_files() == ["/tmp/a.txt", "/tmp/b.txt"]
    assert plugin.save_file() == "/tmp/out.txt"
    assert plugin.pick_directory() == "/tmp/dir"


def test_builtin_plugins_raise_when_unavailable(tmp_path: Path) -> None:
    for plugin in (dialogs(), clipboard(), notifications(), single_instance("x")):
        ctx = _ctx(tmp_path)
        with pytest.raises((NotSupportedError, RuntimeError)):
            if plugin.name == "single_instance":
                plugin.on_startup(ctx)
            else:
                plugin.on_startup(ctx)
                if plugin.name == "dialogs":
                    plugin.open_file()
                elif plugin.name == "clipboard":
                    plugin.read_text()
                else:
                    plugin.send("t")

    with pytest.raises(RuntimeError, match="not started"):
        dialogs().open_file()


def test_clipboard_and_notification_plugins(tmp_path: Path) -> None:
    clip = FakeClipboard()
    notes = FakeNotifications()
    clip_plugin, note_plugin = clipboard(), notifications()
    services = PlatformServices(clipboard=clip, notifications=notes)
    _started_plugin(clip_plugin, services, tmp_path)
    _started_plugin(note_plugin, services, tmp_path)

    clip_plugin.write_text("hello")
    assert clip_plugin.read_text() == "hello"
    note_plugin.send("Title", "Body")
    assert notes.sent == [("Title", "Body")]


def test_single_instance_plugin_forwarding_and_activation(monkeypatch, tmp_path: Path) -> None:
    service = FakeSingleInstance(primary=True)
    calls: list[object] = []
    events: list[object] = []

    class FakeWindow:
        def show(self) -> None:
            calls.append("show")

    monkeypatch.setattr("pywing.window_api.get_window", lambda: FakeWindow())
    unsub = pywing_events.on("second-instance", events.append)
    try:
        received: list[tuple[list[str], str]] = []
        plugin = single_instance(
            "test-app", lambda args, cwd: received.append((args, cwd))
        )
        _started_plugin(plugin, PlatformServices(single_instance=service), tmp_path)
        assert plugin.app_id == "test-app"
        assert service.acquired[0][0] == "test-app"

        callback = service.acquired[0][1]
        callback({"args": ["--open", "x"], "cwd": "/work"})
        assert received == [(["--open", "x"], "/work")]
        assert events == [{"args": ["--open", "x"], "cwd": "/work"}]
        assert calls == ["show"]

        plugin.on_shutdown()
        assert service.released == 1
    finally:
        unsub()
        reset_window_controller()


def test_single_instance_secondary_aborts_startup(tmp_path: Path) -> None:
    service = FakeSingleInstance(primary=False)
    plugin = single_instance("test-app")
    manager = PluginManager([plugin])
    ctx = _ctx(tmp_path, PlatformServices(single_instance=service))
    assert manager.startup(
        app=ctx.app, base_dir=ctx.base_dir, services=ctx.services
    ) is False
    manager.shutdown()
    assert service.released == 1


def test_single_instance_derives_app_id(tmp_path: Path) -> None:
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "My App!"\nentry = "src-pywing/main.py"\n',
        encoding="utf-8",
    )
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    service = FakeSingleInstance()
    plugin = single_instance()
    ctx = _ctx(tmp_path, PlatformServices(single_instance=service))
    plugin.on_startup(ctx)
    assert plugin.app_id == "My-App"


def test_global_shortcut_plugin_registers_and_emits_events(tmp_path: Path):
    from pywing.platforms.capabilities import PlatformServices
    from pywing.plugins.global_shortcut import global_shortcut

    class FakeShortcutService:
        def __init__(self) -> None:
            self.registered: dict[str, object] = {}

        def register(self, shortcut_id, accelerator, callback) -> None:
            self.registered[shortcut_id] = callback

        def unregister(self, shortcut_id) -> bool:
            return self.registered.pop(shortcut_id, None) is not None

        def unregister_all(self) -> None:
            self.registered.clear()

    service = FakeShortcutService()
    plugin = global_shortcut(["Ctrl+Shift+Space"])
    manager = PluginManager([plugin])
    app = App(base_dir=tmp_path)
    events: list[object] = []
    unsub = pywing_events.on("global-shortcut", events.append)
    try:
        assert manager.startup(
            app=app,
            base_dir=tmp_path,
            services=PlatformServices(global_shortcut=service),
        )
        assert service.registered == {}
        manager.window_ready(1)
        assert set(service.registered) == {"Ctrl+Shift+Space"}

        result = plugin.register("Ctrl+Alt+K")
        assert result["shortcut"] == "Ctrl+Alt+K"
        assert isinstance(result["id"], int)
        assert plugin.is_registered("Ctrl+Alt+K") is True
        assert plugin.is_registered("ctrl+shift+space") is True

        toggle_callback = service.registered["Ctrl+Shift+Space"]
        toggle_callback("Pressed")
        toggle_callback("Released")
        assert [e["state"] for e in events] == ["Pressed", "Released"]
        assert events[0]["shortcut"] == "Ctrl+Shift+Space"
        assert isinstance(events[0]["id"], int)

        with pytest.raises(ValueError, match="already registered"):
            plugin.register("ctrl+shift+space")

        assert plugin.unregister("Ctrl+Alt+K") is True
        assert plugin.unregister("Ctrl+Alt+K") is False
        assert "Ctrl+Alt+K" not in service.registered
        plugin.unregister_all()
        assert service.registered == {}
        manager.shutdown()
        assert plugin._service is None
    finally:
        unsub()


def test_global_shortcut_plugin_requires_platform_service(tmp_path: Path) -> None:
    from pywing.platforms.capabilities import NotSupportedError, PlatformServices
    from pywing.plugins.global_shortcut import global_shortcut

    plugin = global_shortcut()
    ctx = PluginContext(
        app=App(base_dir=tmp_path),
        base_dir=tmp_path,
        services=PlatformServices(),
    )
    with pytest.raises(NotSupportedError, match="global shortcuts"):
        plugin.on_startup(ctx)
