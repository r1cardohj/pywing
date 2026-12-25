"""Generate TypeScript command types and typed clients from Python ``@command`` handlers."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import importlib
import importlib.util
import inspect
import json
import re
import sys
import tomllib
import types
import uuid as _uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import (
    Annotated,
    Any,
    Literal,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

from pywing.typed_ipc import (
    TypedIpcError,
    _is_base_model_class,
    async_stream_item_type,
)

DEFAULT_TYPES_OUT = "src/generated/pywing.ts"
_IDENT_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")


def command_function_name(command_name: str) -> str:
    """Convert a snake_case command name into a camelCase TS function name."""
    if "_" in command_name:
        parts = [part for part in command_name.split("_") if part]
        if parts:
            name = parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])
        else:
            name = command_name
    else:
        name = command_name
    if not _IDENT_RE.match(name) or name[0].isdigit():
        raise TypedIpcError(
            f"command {command_name!r} cannot form a valid TS identifier ({name!r})"
        )
    return name


def _ts_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _ts_prop(name: str) -> str:
    return name if _IDENT_RE.match(name) else _ts_string(name)


def _safe_type_hints(obj: Any) -> dict[str, Any]:
    globalns = getattr(obj, "__globals__", None)
    try:
        if globalns is not None:
            return get_type_hints(obj, globalns=globalns, include_extras=True)
        return get_type_hints(obj, include_extras=True)
    except (NameError, TypeError) as exc:
        raise TypedIpcError(f"could not resolve type annotations for {obj!r}: {exc}") from exc


class _TSBuilder:
    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self._owners: dict[str, Any] = {}
        self._seen: set[Any] = set()
        self.type_count = 0

    def _type_ref(self, cls: type, body: Callable[[], str]) -> str:
        name = cls.__name__
        if not _IDENT_RE.match(name):
            raise TypedIpcError(f"model class name {name!r} is not a valid TS identifier")
        owner = self._owners.get(name)
        if owner is not None and owner is not cls:
            raise TypedIpcError(
                f"TypeScript model name collision for {name!r}: "
                f"{owner.__module__}.{owner.__qualname__} vs {cls.__module__}.{cls.__qualname__}; "
                "rename one of the classes"
            )
        self._owners[name] = cls
        if cls not in self._seen:
            self._seen.add(cls)
            self.aliases[name] = ""  # reserve before recursion for self-references
            self.aliases[name] = body()
            self.type_count += 1
        return name

    def render(self, tp: Any) -> str:
        if tp is inspect.Parameter.empty or tp is Any:
            return "unknown"
        origin = get_origin(tp)
        if origin is Annotated:
            return self.render(get_args(tp)[0])

        if tp is str or (isinstance(tp, type) and issubclass(tp, Path)):
            return "string"
        if tp in (_dt.datetime, _dt.date, _uuid.UUID):
            return "string"
        if tp is int or tp is float:
            return "number"
        if tp is bool:
            return "boolean"
        if tp is type(None) or tp is None:
            return "null"

        if origin in (Union, types.UnionType):
            rendered: list[str] = []
            for arg in get_args(tp):
                item = self.render(arg)
                if item not in rendered:
                    rendered.append(item)
            return " | ".join(rendered)

        if origin is Literal:
            return " | ".join(_ts_literal(arg) for arg in get_args(tp))

        if isinstance(tp, type) and issubclass(tp, Enum):
            values = [member.value for member in tp]
            if all(isinstance(v, str) for v in values):
                return " | ".join(_ts_string(v) for v in values) or "never"
            if all(isinstance(v, int) and not isinstance(v, bool) for v in values):
                return " | ".join(str(v) for v in values) or "never"
            raise TypedIpcError(
                f"enum {tp.__name__} has non-string/non-int values which typed IPC cannot map"
            )

        if origin is list:
            (item,) = get_args(tp) or (Any,)
            return f"Array<{self.render(item)}>"

        if origin is tuple:
            args = get_args(tp)
            if len(args) == 2 and args[1] is Ellipsis:
                return f"Array<{self.render(args[0])}>"
            return "[" + ", ".join(self.render(a) for a in args) + "]"

        if origin is dict:
            args = get_args(tp) or (str, Any)
            if args[0] is not str:
                raise TypedIpcError(f"dict key type {args[0]!r} is not str (JSON object keys are strings)")
            return f"Record<string, {self.render(args[1])}>"

        if is_typeddict(tp):
            return self._emit_typed_dict(tp)

        if isinstance(tp, type) and dataclasses.is_dataclass(tp):
            return self._emit_dataclass(tp)

        if _is_base_model_class(tp):
            return self._emit_model(tp)

        raise TypedIpcError(
            f"unsupported command type annotation {tp!r}; use str/int/float/bool/None, "
            "list/dict, Union/Literal, Enum, dataclass, TypedDict, or Pydantic BaseModel"
        )

    def _emit_typed_dict(self, cls: type) -> str:
        hints = _safe_type_hints(cls)
        required = set(getattr(cls, "__required_keys__", set()))

        def body() -> str:
            lines = ["{"]
            for key, field_tp in hints.items():
                optional = "" if key in required else "?"
                lines.append(f"  {_ts_prop(key)}{optional}: {self.render(field_tp)};")
            lines.append("}")
            return "\n".join(lines)

        return self._type_ref(cls, body)

    def _emit_dataclass(self, cls: type) -> str:
        hints = _safe_type_hints(cls)

        def body() -> str:
            lines = ["{"]
            for field in dataclasses.fields(cast(Any, cls)):
                required = (
                    field.default is dataclasses.MISSING
                    and field.default_factory is dataclasses.MISSING
                )
                optional = "" if required else "?"
                field_tp = hints.get(field.name, field.type)
                note = field.metadata.get("description") if field.metadata else None
                if note:
                    lines.append(f"  /** {_jsdoc_safe(str(note))} */")
                lines.append(f"  {_ts_prop(field.name)}{optional}: {self.render(field_tp)};")
            lines.append("}")
            return "\n".join(lines)

        return self._type_ref(cls, body)

    def _emit_model(self, cls: Any) -> str:
        model_fields = cls.model_fields

        def body() -> str:
            lines = ["{"]
            for name, info in model_fields.items():
                alias = getattr(info, "alias", None)
                if alias is not None and alias != name:
                    raise TypedIpcError(
                        f"{cls.__name__}.{name} defines custom alias {alias!r}; "
                        "custom field aliases are not supported by typed IPC yet — use field names"
                    )
                optional = "" if info.is_required() else "?"
                doc_parts: list[str] = []
                if info.description:
                    doc_parts.append(str(info.description))
                constraints = _model_constraints(info)
                if constraints:
                    doc_parts.append(constraints)
                if doc_parts:
                    lines.append(f"  /** {_jsdoc_safe(' — '.join(doc_parts))} */")
                field_type = self.render(info.annotation)
                lines.append(f"  {_ts_prop(name)}{optional}: {field_type};")
            lines.append("}")
            return "\n".join(lines)

        return self._type_ref(cls, body)

    def render_command_args(self, handler: Callable[..., Any], command_name: str) -> tuple[str, bool]:
        sig = inspect.signature(handler)
        hints = _safe_type_hints(handler)
        fields: list[str] = []
        has_required = False
        for param in sig.parameters.values():
            if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                raise TypedIpcError(
                    f"command {command_name!r} uses *args/**kwargs which cannot be typed; "
                    "declare explicit typed parameters"
                )
            has_default = param.default is not inspect.Parameter.empty
            if not has_default:
                has_required = True
            suffix = "?" if has_default else ""
            tp = hints.get(param.name, inspect.Parameter.empty)
            rendered = self.render(tp)
            fields.append(f"  {_ts_prop(param.name)}{suffix}: {rendered};")
        if not fields:
            return "Record<string, never>", False
        optional_keys = not has_required
        return "{\n" + "\n".join(fields) + "\n}", optional_keys

    def render_return(self, handler: Callable[..., Any]) -> str:
        hints = _safe_type_hints(handler)
        sig = inspect.signature(handler)
        tp = hints.get("return", sig.return_annotation)
        if tp is type(None) or tp is None:
            return "void"
        return self.render(tp)


def _jsdoc_safe(text: str) -> str:
    return text.replace("*/", "* /").replace("\r\n", "\n").replace("\n", " ")


def _model_constraints(info: Any) -> str:
    parts: list[str] = []
    for item in getattr(info, "metadata", ()) or ():
        for attr, label in (
            ("gt", ">"),
            ("ge", ">="),
            ("lt", "<"),
            ("le", "<="),
            ("min_length", "minLength="),
            ("max_length", "maxLength="),
            ("pattern", "pattern="),
        ):
            value = getattr(item, attr, None)
            if value is not None:
                parts.append(f"{label}{value}")
    return ", ".join(parts)


def _ts_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (str, int, float)):
        return json.dumps(value, ensure_ascii=False)
    raise TypedIpcError(f"unsupported Literal value {value!r}")


def event_key(event_name: str) -> str:
    """Convert an event name into a camelCase TS key (e.g. ``notes:changed`` -> ``notesChanged``)."""
    parts = [p for p in re.split(r"[^A-Za-z0-9$]+", event_name) if p]
    if parts:
        name = parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])
    else:
        name = event_name
    if not _IDENT_RE.match(name):
        raise TypedIpcError(
            f"event name {event_name!r} cannot form a valid TS events key ({name!r})"
        )
    return name


def _declaration_doc(evt: Any) -> str:
    source_file = getattr(evt, "_source_file", None)
    line_no = getattr(evt, "_source_line", None)
    if not source_file or not isinstance(line_no, int) or line_no <= 1:
        return ""
    try:
        lines = Path(source_file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    comments: list[str] = []
    idx = min(line_no - 2, len(lines) - 1)
    steps = 0
    while idx >= 0 and steps < 30:
        text = lines[idx].strip()
        if not text.startswith("#"):
            break
        body = text[1:].strip()
        if body and not body.startswith("noqa") and not body.startswith("type:"):
            comments.append(body)
        idx -= 1
        steps += 1
    comments.reverse()
    return " ".join(comments)


def render_typescript(
    commands: Mapping[str, Callable[..., Any]],
    events: Mapping[str, Any] | None = None,
) -> tuple[str, int, int]:
    """Render a deterministic TypeScript module for commands and typed events."""
    builder = _TSBuilder()
    entries: list[tuple[str, str, str, str, bool, bool]] = []
    used_fns: dict[str, str] = {}

    for cmd_name in sorted(commands):
        handler = commands[cmd_name]
        if ":" in cmd_name:
            continue
        fn_name = command_function_name(cmd_name)
        if fn_name in used_fns:
            raise TypedIpcError(
                f"commands {used_fns[fn_name]!r} and {cmd_name!r} both map to TS function {fn_name!r}"
            )
        used_fns[fn_name] = cmd_name
        try:
            args_type, all_optional = builder.render_command_args(handler, cmd_name)
            is_stream, item_type = async_stream_item_type(handler)
            if not is_stream and inspect.isasyncgenfunction(handler):
                raise TypedIpcError(
                    "async generator command must declare an AsyncIterator[T], "
                    "AsyncIterable[T], or AsyncGenerator[T, S] return type"
                )
            result_type = builder.render(item_type) if is_stream else builder.render_return(handler)
        except TypedIpcError as exc:
            raise TypedIpcError(f"command {cmd_name!r}: {exc}") from exc
        entries.append((cmd_name, fn_name, args_type, result_type, all_optional, is_stream))

    event_entries: list[tuple[str, str, str, str]] = []
    used_event_keys: dict[str, str] = {}
    for ev_name in sorted(events or {}):
        evt = (events or {})[ev_name]
        key = event_key(ev_name)
        if key in used_event_keys:
            raise TypedIpcError(
                f"events {used_event_keys[key]!r} and {ev_name!r} both map to TS events key {key!r}"
            )
        used_event_keys[key] = ev_name
        try:
            payload_ts = builder.render(getattr(evt, "payload_type", Any))
        except TypedIpcError as exc:
            raise TypedIpcError(f"event {ev_name!r}: {exc}") from exc
        event_entries.append((ev_name, key, payload_ts, _declaration_doc(evt)))

    type_defs_block = "\n\n".join(
        f"export type {name} = {body};"
        for name, body in sorted(builder.aliases.items())
    )

    map_lines = ["export type PywingCommandMap = {"]
    for cmd_name, _fn_name, args_type, result_type, _, is_stream in entries:
        indented_args = args_type.replace("\n", "\n  ")
        mapped_result = f"AsyncIterable<{result_type}>" if is_stream else result_type
        map_lines.append(
            f"  {_ts_string(cmd_name)}: {{ args: {indented_args}; result: {mapped_result} }};"
        )
    map_lines.append("};")

    api_lines = ["export const api = {"]
    for cmd_name, fn_name, args_type, result_type, all_optional, is_stream in entries:
        indented_args = args_type.replace("\n", "\n  ")
        call = "invokeStream" if is_stream else "invoke"
        if args_type == "Record<string, never>":
            if is_stream:
                api_lines.append(
                    f"  {fn_name}: (options?: InvokeOptions) => invokeStream<{result_type}>({_ts_string(cmd_name)}, {{}}, options),"
                )
            else:
                api_lines.append(
                    f"  {fn_name}: (options?: InvokeOptions) => invoke<{result_type}>({_ts_string(cmd_name)}, {{}}, options),"
                )
        elif all_optional:
            api_lines.append(
                f"  {fn_name}: (args?: {indented_args}, options?: InvokeOptions) => {call}<{result_type}>({_ts_string(cmd_name)}, args ?? {{}}, options),"
            )
        else:
            api_lines.append(
                f"  {fn_name}: (args: {indented_args}, options?: InvokeOptions) => {call}<{result_type}>({_ts_string(cmd_name)}, args, options),"
            )
    api_lines.append("} as const;")

    imports: list[str] = []
    if event_entries:
        imports.append("event")
    imports.append("invoke")
    if any(entry[5] for entry in entries):
        imports.append("invokeStream")
    if entries:
        imports.append("type InvokeOptions")
    import_names = ", ".join(imports)
    sections = [
        "// Generated by `pyw types` (pywing typed IPC). Do not edit by hand.\n"
        "// Re-run `pyw types` after changing @command signatures or typed_event declarations, or run `pyw types --check` in CI.\n"
        f'import {{ {import_names} }} from "@pywing/api";'
    ]
    if type_defs_block:
        sections.append(type_defs_block)
    sections.append("\n".join(map_lines))
    sections.append("\n".join(api_lines))

    if event_entries:
        ev_lines = [
            "/** Typed events declared with `typed_event()` on the Python side. */",
            "export const events = {",
        ]
        for ev_name, key, payload_ts, doc in event_entries:
            if doc:
                ev_lines.append(f"  /** {_jsdoc_safe(doc)} */")
            ev_lines.append(f"  {key}: event<{payload_ts}>({_ts_string(ev_name)}),")
        ev_lines.append("} as const;")
        sections.append("\n".join(ev_lines))

    return "\n\n".join(sections) + "\n", len(entries), builder.type_count


def _project_types_out(root: Path, configured: str | None = None) -> Path:
    if configured:
        rel = Path(configured)
    else:
        config_path = root / "pywing.toml"
        value: str | None = None
        if config_path.is_file():
            data = tomllib.loads(config_path.read_text(encoding="utf-8"))
            ipc_cfg = data.get("ipc") or {}
            if isinstance(ipc_cfg, dict) and isinstance(ipc_cfg.get("types_out"), str):
                value = ipc_cfg["types_out"].strip() or None
        rel = Path(value or DEFAULT_TYPES_OUT)
    return rel if rel.is_absolute() else (root / rel)


@contextmanager
def _entry_module_loaded(root: Path, entry: Path) -> Iterator[None]:
    """Import entry with sys.modules/sys.path kept alive for lazy type resolution.

    TypedDict and dataclass field forward refs resolve through ``sys.modules`` when
    ``get_type_hints`` runs, so the module must remain registered until rendering
    finishes, not just until ``exec_module`` returns.
    """
    from pywing.commands import get_global_registry
    from pywing.typed_events import _EVENTS

    registry = get_global_registry()
    saved_commands = dict(registry._commands)
    saved_events = dict(_EVENTS)
    root_resolved = root.resolve()
    entry_parent = str(entry.parent.resolve())
    old_path = list(sys.path)
    module_name = f"_pywing_ipc_entry_{id(entry)}"
    had_previous = module_name in sys.modules
    previous_module = sys.modules.get(module_name)
    try:
        for candidate in (entry_parent, str(root_resolved)):
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
        spec = importlib.util.spec_from_file_location(module_name, entry)
        if spec is None or spec.loader is None:
            raise TypedIpcError(f"cannot load entry module: {entry}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        yield
    except TypedIpcError:
        raise
    except Exception as exc:
        raise TypedIpcError(f"importing app modules failed: {exc}") from exc
    finally:
        sys.path[:] = old_path
        if had_previous and previous_module is not None:
            sys.modules[module_name] = previous_module
        else:
            sys.modules.pop(module_name, None)
        registry._commands.clear()
        registry._commands.update(saved_commands)
        _EVENTS.clear()
        _EVENTS.update(saved_events)


def _collect_from_loaded(
    root: Path,
    entry: Path,
    extra_modules: Sequence[str],
) -> tuple[dict[str, Callable[..., Any]], dict[str, Any]]:
    from pywing.commands import get_global_registry
    from pywing.typed_events import get_typed_events

    for mod_name in extra_modules:
        importlib.import_module(mod_name)

    root_resolved = root.resolve()

    def in_project(src_file: str | None) -> bool:
        if not src_file:
            return False
        try:
            return Path(src_file).resolve().is_relative_to(root_resolved)
        except OSError:
            return False

    collected: dict[str, Callable[..., Any]] = {}
    for name, handler in sorted(list(get_global_registry()._commands.items())):
        if name.startswith("plugin:"):
            continue
        fn = getattr(handler, "__func__", handler)
        try:
            src = inspect.getsourcefile(fn) or inspect.getsourcefile(handler)
        except (TypeError, OSError):
            src = None
        if src and in_project(src):
            collected[name] = handler

    events: dict[str, Any] = {}
    for name, evt in sorted(list(get_typed_events().items())):
        if name.startswith("pywing:"):
            continue
        if in_project(getattr(evt, "_source_file", None)):
            events[name] = evt
    return collected, events


def collect_app_api_in_process(
    root: Path,
    entry: Path,
    extra_modules: Sequence[str] = (),
) -> tuple[dict[str, Callable[..., Any]], dict[str, Any]]:
    with _entry_module_loaded(root, entry):
        return _collect_from_loaded(root, entry, extra_modules)


def collect_commands_in_process(
    root: Path,
    entry: Path,
    extra_modules: Sequence[str] = (),
) -> dict[str, Callable[..., Any]]:
    return collect_app_api_in_process(root, entry, extra_modules)[0]


def collect_and_render(
    root: Path,
    entry: Path,
    extra_modules: Sequence[str] = (),
) -> tuple[str, int, int, int]:
    with _entry_module_loaded(root, entry):
        commands, events = _collect_from_loaded(root, entry, extra_modules)
        code, cmd_count, type_count = render_typescript(commands, events)
    return code, cmd_count, type_count, len(events)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Internal typed IPC codegen worker")
    parser.add_argument("--root", required=True)
    parser.add_argument("--entry", required=True)
    parser.add_argument("--module", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        code, count, type_count, event_count = collect_and_render(
            Path(args.root), Path(args.entry), args.module
        )
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    sys.stdout.write(
        json.dumps(
            {
                "code": code,
                "commands": count,
                "types": type_count,
                "events": event_count,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def ipc_config(root: Path) -> dict[str, Any]:
    config_path = Path(root) / "pywing.toml"
    if not config_path.is_file():
        return {}
    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    ipc = data.get("ipc") or {}
    if not isinstance(ipc, dict):
        raise ValueError("[ipc] in pywing.toml must be a table")
    if "types_out" in ipc and not isinstance(ipc["types_out"], str):
        raise ValueError("[ipc].types_out must be a string path")
    if "auto_generate" in ipc and not isinstance(ipc["auto_generate"], bool):
        raise ValueError("[ipc].auto_generate must be a boolean")
    return ipc


def should_auto_generate(
    root: Path, target: Path, override: bool | None = None
) -> bool:
    if override is not None:
        return bool(override)
    cfg = ipc_config(root)
    if "auto_generate" in cfg:
        return bool(cfg["auto_generate"])
    return Path(target).is_file()


def run_codegen_subprocess(
    root: Path,
    entry: Path,
    extra_modules: Sequence[str] = (),
) -> dict[str, Any]:
    import os
    import subprocess

    cmd = [
        sys.executable,
        "-m",
        "pywing.ipc_codegen",
        "--root",
        str(root),
        "--entry",
        str(entry),
    ]
    for mod in extra_modules:
        cmd.extend(["--module", mod])

    env = dict(os.environ)
    package_parent = str(Path(__file__).resolve().parents[1])
    existing_pp = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        package_parent + os.pathsep + existing_pp if existing_pp else package_parent
    )
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise TypedIpcError(f"could not run type generator subprocess: {exc}") from exc

    if proc.returncode != 0:
        lines = [line for line in (proc.stderr or "").strip().splitlines() if line.strip()]
        detail = lines[-1] if lines else (proc.stdout.strip()[:300] or "unknown error")
        raise TypedIpcError(f"type generation failed: {detail}")

    try:
        payload = json.loads(proc.stdout)
        assert isinstance(payload["code"], str)
    except (json.JSONDecodeError, KeyError, TypeError, AssertionError) as exc:
        raise TypedIpcError(
            f"type generator returned invalid payload: {proc.stdout[:300]}"
        ) from exc
    return payload


def write_types_file(target: Path, code: str) -> bool:
    target = Path(target)
    existing = target.read_text(encoding="utf-8") if target.is_file() else None
    if existing == code:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8", newline="\n")
    return True


def auto_generate_types(
    project: Any,
    *,
    override: bool | None = None,
    extra_modules: Sequence[str] = (),
) -> tuple[bool, bool]:
    """Run auto type generation if enabled. Returns ``(ran, changed)``."""
    target = _project_types_out(project.root)
    if not should_auto_generate(project.root, target, override=override):
        return False, False
    payload = run_codegen_subprocess(project.root, project.entry, extra_modules)
    changed = write_types_file(target, payload["code"])
    return True, changed
