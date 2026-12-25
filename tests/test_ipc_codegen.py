from __future__ import annotations

import shutil
import subprocess
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import pytest
from click.testing import CliRunner
from pydantic import BaseModel, Field

from pywing.cli import main
from pywing.ipc_codegen import command_function_name, render_typescript
from pywing.typed_ipc import TypedIpcError


class Color(str, Enum):
    RED = "red"
    BLUE = "blue"


class Item(BaseModel):
    name: str = Field(min_length=1, description="item name")
    count: int = 1


@dataclass
class Options:
    enabled: bool = True
    labels: list[str] = field(default_factory=list)


class CreateArgs(BaseModel):
    title: str
    color: Color = Color.RED
    tags: list[str] | None = None
    mode: Literal["a", "b"] = "a"
    extra: dict[str, int] = Field(default_factory=dict)


def read_file(path: str, encoding: str = "utf-8") -> str:
    return ""


def create_item(item: Item, options: Options, req: CreateArgs | None = None) -> Item:
    raise NotImplementedError


def notify(message: str) -> None:
    return None


async def ping() -> None:
    return None


async def stream_items(count: int = 2) -> "AsyncIterator[Item]":
    for _ in range(count):
        yield Item(name="x")


async def stream_text() -> "AsyncGenerator[str, None]":
    yield "token"


async def untyped_generator():
    yield 1


class AliasModel(BaseModel):
    real_name: str = Field(alias="otherName")


class CustomAliasArgs(BaseModel):
    value: AliasModel


def use_alias(arg: CustomAliasArgs) -> str:
    return ""


def bad_args(*args: Any, **kwargs: Any) -> None:
    return None


def wrong_set(values: set[str]) -> None:
    return None


def test_camel_case_naming_rules() -> None:
    assert command_function_name("read_file") == "readFile"
    assert command_function_name("list_all_files") == "listAllFiles"
    assert command_function_name("readFile") == "readFile"
    assert command_function_name("ping") == "ping"


def test_render_typescript_full_contract() -> None:
    code, count, type_count = render_typescript(
        {
            "read_file": read_file,
            "create_item": create_item,
            "notify": notify,
            "ping": ping,
        }
    )
    assert count == 4
    assert type_count >= 3
    assert 'import { invoke, type InvokeOptions } from "@pywing/api";' in code

    # Function names camelCase, parameter keys keep exact Python names (snake_case).
    assert "createItem:" in code
    assert "readFile:" in code
    assert "notify:" in code and "ping:" in code
    assert "options:" in code
    assert "req?:" in code

    # Optional defaults map to optional properties.
    assert "encoding?: string;" in code
    # Return types.
    assert "readFile: (args:" in code
    assert 'invoke<string>("read_file", args, options)' in code
    assert 'invoke<void>("notify"' in code
    assert 'invoke<void>("ping", {}, options)' in code
    assert 'result: void' in code

    # Model types and enum unions.
    assert "export type Item = {" in code
    assert "export type Options = {" in code
    assert "export type CreateArgs = {" in code
    assert '"red" | "blue"' in code
    assert '"a" | "b"' in code
    assert "minLength=1" in code and "item name" in code
    assert "PywingCommandMap" in code


def test_stream_typescript_codegen_and_untyped_generator_rejected() -> None:
    code, count, _ = render_typescript(
        {"stream_items": stream_items, "stream_text": stream_text, "ping": ping}
    )
    assert count == 3
    assert 'import { invoke, invokeStream, type InvokeOptions } from "@pywing/api";' in code
    assert 'streamItems: (args?: {' in code
    assert 'options?: InvokeOptions) => invokeStream<Item>("stream_items", args ?? {}, options)' in code
    assert 'streamText: (options?: InvokeOptions) => invokeStream<string>("stream_text", {}, options)' in code
    assert '"stream_items": { args:' in code and 'result: AsyncIterable<Item>' in code
    assert 'ping: (options?: InvokeOptions) => invoke<void>("ping", {}, options)' in code

    with pytest.raises(TypedIpcError, match="async generator.*return type"):
        render_typescript({"untyped_generator": untyped_generator})


def test_model_name_collision_and_fn_collision_rejected() -> None:
    cls1 = type("Dup", (BaseModel,), {"__annotations__": {"a": int}})
    cls2 = type("Dup", (BaseModel,), {"__annotations__": {"b": int}})

    def one(x):
        return x.a

    def two(y):
        return y.b

    one.__annotations__["x"] = cls1
    two.__annotations__["y"] = cls2

    with pytest.raises(TypedIpcError, match="model name collision"):
        render_typescript({"one": one, "two": two})

    def read_file(path: str) -> str:
        return path

    def readFile(path: str) -> str:
        return path

    with pytest.raises(TypedIpcError, match="both map to TS function"):
        render_typescript({"read_file": read_file, "readFile": readFile})


def test_alias_varargs_and_unsupported_types_rejected() -> None:
    for fn in (use_alias, bad_args, wrong_set):
        with pytest.raises(TypedIpcError) as excinfo:
            render_typescript({fn.__name__: fn})
        assert fn.__name__ in str(excinfo.value)


def _write_typed_project(root: Path) -> Path:
    entry_dir = root / "src-pywing"
    entry_dir.mkdir(parents=True)
    (root / "pywing.toml").write_text(
        '[app]\nname = "typed-demo"\nentry = "src-pywing/main.py"\n',
        encoding="utf-8",
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "typed-demo"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    entry = entry_dir / "main.py"
    entry.write_text(
        "from pydantic import BaseModel, Field\n"
        "from pywing import command\n"
        "class EchoArgs(BaseModel):\n"
        "    text: str = Field(min_length=1)\n"
        "    times: int = 1\n"
        "@command\n"
        "def echo_text(args: EchoArgs, upper: bool = False) -> str:\n"
        "    s = args.text * args.times\n"
        "    return s.upper() if upper else s\n",
        encoding="utf-8",
    )
    return entry


def test_cli_types_generation_check_config_and_stdout(tmp_path: Path) -> None:
    root = tmp_path / "app"
    root.mkdir()
    _write_typed_project(root)
    runner = CliRunner()

    gen = runner.invoke(main, ["types", "--path", str(root)])
    assert gen.exit_code == 0, gen.output
    target = root / "src" / "generated" / "pywing.ts"
    assert target.is_file()
    raw = target.read_bytes()
    assert b"\r\n" not in raw  # LF line endings for cross-platform --check
    text = raw.decode("utf-8")
    assert "echoText:" in text and "EchoArgs" in text

    # CRLF on disk must still satisfy --check.
    target.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    chk = runner.invoke(main, ["types", "--path", str(root), "--check"])
    assert chk.exit_code == 0, chk.output

    # Changing source signature makes --check fail without writing.
    entry = root / "src-pywing" / "main.py"
    entry.write_text(entry.read_text(encoding="utf-8") + "\n@command\ndef ping_extra() -> int:\n    return 1\n", encoding="utf-8")
    before = target.read_bytes()
    stale = runner.invoke(main, ["types", "--path", str(root), "--check"])
    assert stale.exit_code != 0 and "out of date" in stale.output
    assert target.read_bytes() == before

    # Custom [ipc].types_out in pywing.toml.
    cfg = root / "pywing.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[ipc]\ntypes_out = "custom/typed.ts"\n', encoding="utf-8")
    gen2 = runner.invoke(main, ["types", "--path", str(root)])
    assert gen2.exit_code == 0, gen2.output
    assert (root / "custom" / "typed.ts").is_file()

    std = runner.invoke(main, ["types", "--path", str(root), "--stdout"])
    assert std.exit_code == 0 and "pingExtra" in std.output


def test_cli_types_reports_unsupported_annotation_cleanly(tmp_path: Path) -> None:
    root = tmp_path / "app"
    root.mkdir()
    entry = _write_typed_project(root)
    entry.write_text(
        "from pywing import command\n@command\ndef bad(values: set[str]) -> int:\n    return len(values)\n",
        encoding="utf-8",
    )
    res = CliRunner().invoke(main, ["types", "--path", str(root)])
    assert res.exit_code != 0
    assert "bad" in res.output and "set" in res.output


def test_generated_stream_typescript_compiles_and_checks_iteration(tmp_path: Path) -> None:
    node = shutil.which("node")
    tsc = Path(__file__).parents[1] / "packages" / "api" / "node_modules" / "typescript" / "bin" / "tsc"
    if node is None or not tsc.is_file():
        pytest.skip("node and local typescript required")

    code, _, _ = render_typescript({"stream_items": stream_items, "stream_text": stream_text})
    gen = tmp_path / "gen"
    gen.mkdir()
    (gen / "pywing.ts").write_text(code, encoding="utf-8")
    (gen / "consumer.ts").write_text(
        """import { api } from "./pywing";
import type { PywingCommandMap } from "./pywing";

async function check() {
  const items: AsyncIterable<import("./pywing").Item> = api.streamItems({ count: 3 }, { signal: new AbortController().signal });
  for await (const item of items) {
    item.name.toUpperCase();
    // @ts-expect-error name is string
    const n: number = item.name;
    console.log(n);
  }
  for await (const text of api.streamText()) text.toUpperCase();
  const mapResult: PywingCommandMap["stream_items"]["result"] = api.streamItems();
  void mapResult;
  // @ts-expect-error count must be number
  api.streamItems({ count: "many" });
}
void check();
""",
        encoding="utf-8",
    )
    api_index = (Path(__file__).parents[1] / "packages" / "api" / "src" / "index.ts").resolve()
    import json
    (tmp_path / "tsconfig.json").write_text(
        json.dumps({
            "compilerOptions": {
                "strict": True, "noEmit": True, "target": "ES2022",
                "module": "ESNext", "moduleResolution": "bundler",
                "skipLibCheck": True,
                "paths": {"@pywing/api": [str(api_index).replace("\\", "/")]},
            },
            "include": ["gen/*.ts"],
        }),
        encoding="utf-8",
    )
    proc = subprocess.run([node, str(tsc), "-p", str(tmp_path / "tsconfig.json")], capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_generated_typescript_compiles_and_enforces_types_with_tsc(tmp_path: Path) -> None:
    node = shutil.which("node")
    tsc_candidates = [
        Path(__file__).parents[1] / "packages" / "api" / "node_modules" / "typescript" / "bin" / "tsc",
    ]
    tsc = next((p for p in tsc_candidates if p.is_file()), None)
    if node is None or tsc is None:
        pytest.skip("node and local typescript are required")

    code, _, _ = render_typescript(
        {"read_file": read_file, "create_item": create_item, "notify": notify, "ping": ping}
    )
    gen_dir = tmp_path / "gen"
    gen_dir.mkdir(parents=True)
    (gen_dir / "pywing.ts").write_text(code, encoding="utf-8")
    consumer = """
import { api } from "./pywing";

async function check() {
  const text = await api.readFile({ path: "a.txt" });
  text.toUpperCase();
  await api.readFile({ path: "a.txt", encoding: "utf-8" });
  // @ts-expect-error missing required path
  await api.readFile({});
  // @ts-expect-error wrong type for path
  await api.readFile({ path: 123 });
  // @ts-expect-error unknown parameter is rejected
  await api.readFile({ path: "a", encodingX: "utf8" });

  const item = await api.createItem({ item: { name: "x" }, options: {} });
  item.name.toUpperCase();
  // @ts-expect-error item.name must be string
  const bad: number = item.name;

  await api.ping();
  await api.notify({ message: "hi" });
}
void check();
"""
    (gen_dir / "consumer.ts").write_text(consumer, encoding="utf-8")
    api_index = (Path(__file__).parents[1] / "packages" / "api" / "src" / "index.ts").resolve()
    import json

    (tmp_path / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "strict": True,
                    "noEmit": True,
                    "target": "ES2022",
                    "module": "ESNext",
                    "moduleResolution": "bundler",
                    "skipLibCheck": True,
                    "paths": {"@pywing/api": [str(api_index).replace("\\", "/")]},
                },
                "include": ["gen/*.ts"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(tsc), "-p", str(tmp_path / "tsconfig.json")],
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_fastbuild_dependency_plan_always_includes_pydantic(tmp_path: Path) -> None:
    from pywing.fastbuild.deps import resolve_dependencies
    from pywing.project import load_project

    for name, body in (
        ("with-pyd", "from pydantic import BaseModel\nclass M(BaseModel):\n    x: int\n"),
        ("without-pyd", "from dataclasses import dataclass\n@dataclass\nclass M:\n    x: int\n"),
        ("scalar-only", "def f(x: int) -> int:\n    return x\n"),
    ):
        src = tmp_path / name
        entry = _write_typed_project(src)
        entry.write_text(body + "\nfrom pywing import command\n", encoding="utf-8")
        project = load_project(src)
        plan = resolve_dependencies(project, log=lambda _msg: None)
        pkg_names = {pkg.name.lower() for pkg in plan.packages}
        assert "pydantic" in pkg_names
        assert "pydantic-core" in pkg_names


def test_render_typescript_with_typed_events_and_shared_models(tmp_path: Path) -> None:
    from pywing.typed_events import TypedEvent

    ProgressPayload = Item  # reuse module-level BaseModel Item
    source = tmp_path / "events_decl.py"
    source.write_text("# Upload progress payload\nProgress = typed_event('progress', Item)\n", encoding="utf-8")
    ev1 = TypedEvent("progress", ProgressPayload)
    ev1._source_file = str(source)
    ev1._source_line = 2

    @dataclass
    class NoteItem:
        note_id: str

    ev2 = TypedEvent("notes:changed", NoteItem)

    code, count, _ = render_typescript(
        {"create_item": create_item}, {"progress": ev1, "notes:changed": ev2}
    )
    assert 'import { event, invoke, type InvokeOptions } from "@pywing/api";' in code
    assert "export const events = {" in code
    assert 'progress: event<Item>("progress")' in code
    assert 'notesChanged: event<NoteItem>("notes:changed")' in code
    assert "/** Upload progress payload */" in code
    # Shared model only emitted once (Item referenced by both command and event).
    assert code.count("export type Item = {") == 1

    # No events -> no event import and no events block.
    plain, _, _ = render_typescript({"read_file": read_file})
    assert "event<" not in plain and "events = {" not in plain
    assert 'import { invoke, type InvokeOptions } from "@pywing/api";' in plain
    assert count == 1


def test_event_key_collision_rejected() -> None:
    from pywing.typed_events import TypedEvent

    e1 = TypedEvent("notes:changed", Item)
    e2 = TypedEvent("notes_changed", Item)
    with pytest.raises(TypedIpcError, match="both map to TS events key"):
        render_typescript({}, {"notes:changed": e1, "notes_changed": e2})


def test_cli_types_collects_typed_events(tmp_path: Path) -> None:
    root = tmp_path / "typed-ev-app"
    entry_dir = root / "src-pywing"
    entry_dir.mkdir(parents=True)
    (root / "pywing.toml").write_text(
        '[app]\nname = "tev"\nentry = "src-pywing/main.py"\n', encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "tev"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    entry = entry_dir / "main.py"
    base_src = (
        "from pydantic import BaseModel\n"
        "from pywing import command, typed_event\n"
        "class Step(BaseModel):\n"
        "    done: int\n"
        "    total: int\n"
        "# Sent while exporting files\n"
        "Progress = typed_event('export-progress', Step)\n"
        "LabelChanged = typed_event('label:changed', str)\n"
        "@command\n"
        "def start_export(path: str) -> bool:\n"
        "    return True\n"
    )
    entry.write_text(base_src, encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(main, ["types", "--path", str(root)])
    assert res.exit_code == 0, res.output
    out_file = root / "src" / "generated" / "pywing.ts"
    text = out_file.read_text(encoding="utf-8")
    assert 'import { event, invoke, type InvokeOptions } from "@pywing/api";' in text
    assert 'exportProgress: event<Step>("export-progress")' in text
    assert 'labelChanged: event<string>("label:changed")' in text
    assert "/** Sent while exporting files */" in text

    chk = runner.invoke(main, ["types", "--path", str(root), "--check"])
    assert chk.exit_code == 0, chk.output

    entry.write_text(base_src + "\nExtra = typed_event('extra', int)\n", encoding="utf-8")
    chk2 = runner.invoke(main, ["types", "--path", str(root), "--check"])
    assert chk2.exit_code != 0 and "out of date" in chk2.output


def test_generated_typescript_events_compile_with_tsc(tmp_path: Path) -> None:
    from pywing.typed_events import TypedEvent

    node = shutil.which("node")
    tsc = Path(__file__).parents[1] / "packages" / "api" / "node_modules" / "typescript" / "bin" / "tsc"
    if node is None or not tsc.is_file():
        pytest.skip("node and local typescript required")

    class ExportProgress(BaseModel):
        done: int
        total: int
        name: str

    events = {"export-progress": TypedEvent("export-progress", ExportProgress)}
    code, _, _ = render_typescript({}, events)

    gen = tmp_path / "gen"
    gen.mkdir()
    (gen / "pywing.ts").write_text(code, encoding="utf-8")
    (gen / "consumer.ts").write_text(
        """import { events } from "./pywing";

const off = events.exportProgress.on((p) => {
  const n: number = p.done;
  const s: string = p.name;
  // @ts-expect-error done is number, not string
  const bad: string = p.done;
  // @ts-expect-error nonexistent field
  console.log(p.missing);
  console.log(n, s);
});
off();
const offOnce = events.exportProgress.once((p) => p.total.toFixed());
offOnce();
""",
        encoding="utf-8",
    )
    api_index = (Path(__file__).parents[1] / "packages" / "api" / "src" / "index.ts").resolve()
    import json

    (tmp_path / "tsconfig.json").write_text(
        json.dumps({
            "compilerOptions": {
                "strict": True, "noEmit": True, "target": "ES2022",
                "module": "ESNext", "moduleResolution": "bundler",
                "skipLibCheck": True,
                "paths": {"@pywing/api": [str(api_index).replace("\\", "/")]},
            },
            "include": ["gen/*.ts"],
        }),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(tsc), "-p", str(tmp_path / "tsconfig.json")],
        capture_output=True, text=True, timeout=90,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_future_annotations_nested_typeddict_forwardref_in_entry(tmp_path: Path) -> None:
    root = tmp_path / "fut-app"
    entry_dir = root / "src-pywing"
    entry_dir.mkdir(parents=True)
    (root / "pywing.toml").write_text(
        '[app]\nname = "fut"\nentry = "src-pywing/main.py"\n', encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fut"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (entry_dir / "main.py").write_text(
        "from __future__ import annotations\n"
        "from typing import Literal, TypedDict\n"
        "from pywing import command\n"
        "class Item(TypedDict):\n"
        "    path: str\n"
        "class Result(TypedDict):\n"
        "    items: list[Item]\n"
        "    ok: bool\n"
        "class DirT(TypedDict):\n"
        "    kind: Literal['dir']\n"
        "    path: str\n"
        "class FileT(TypedDict):\n"
        "    kind: Literal['file']\n"
        "    path: str\n"
        "    parent: str\n"
        "@command\n"
        "def search(path: str) -> Result:\n"
        "    return {'items': [], 'ok': True}\n"
        "@command\n"
        "def target() -> DirT | FileT | None:\n"
        "    return None\n",
        encoding="utf-8",
    )
    res = CliRunner().invoke(main, ["types", "--path", str(root)])
    assert res.exit_code == 0, res.output
    ts = (root / "src" / "generated" / "pywing.ts").read_text(encoding="utf-8")
    assert "export type Item = {" in ts and "export type Result = {" in ts
    assert "items: Array<Item>;" in ts
    assert "DirT | FileT | null" in ts
