from __future__ import annotations

import shutil
import subprocess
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
    assert 'import { invoke } from "@pywing/api";' in code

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
    assert 'invoke<string>("read_file", args)' in code
    assert 'invoke<void>("notify"' in code
    assert 'invoke<void>("ping")' in code
    assert 'result: void' in code

    # Model types and enum unions.
    assert "export type Item = {" in code
    assert "export type Options = {" in code
    assert "export type CreateArgs = {" in code
    assert '"red" | "blue"' in code
    assert '"a" | "b"' in code
    assert "minLength=1" in code and "item name" in code
    assert "PywingCommandMap" in code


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


def test_fastbuild_dependency_plan_bundles_pydantic_only_when_imported(tmp_path: Path) -> None:
    from pywing.fastbuild.deps import resolve_dependencies
    from pywing.project import load_project

    for name, body, expect_pydantic in (
        (
            "with-pyd",
            "from pydantic import BaseModel\nclass M(BaseModel):\n    x: int\n",
            True,
        ),
        ("without-pyd", "from dataclasses import dataclass\n@dataclass\nclass M:\n    x: int\n", False),
    ):
        src = tmp_path / name
        entry = _write_typed_project(src)
        entry.write_text(body + "\nfrom pywing import command\n@command\ndef f(m: M) -> str:\n    return 'ok'\n", encoding="utf-8")
        project = load_project(src)
        plan = resolve_dependencies(project, log=lambda _msg: None)
        pkg_names = {pkg.name.lower() for pkg in plan.packages}
        assert ("pydantic" in pkg_names) is expect_pydantic
        if expect_pydantic:
            assert "pydantic-core" in pkg_names
