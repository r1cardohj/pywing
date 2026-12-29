"""Pure-Python Windows VERSIONINFO and icon resource patching via UpdateResourceW."""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes
from pathlib import Path

from .winapp import WindowsVersionInfo

RT_ICON = 3
RT_GROUP_ICON = 14
RT_VERSION = 16
LANG_EN_US = 0x0409
CP_UTF8_UNICODE = 1200


def _pad4(data: bytes) -> bytes:
    remainder = len(data) % 4
    return data if remainder == 0 else data + b"\0" * (4 - remainder)


def _container_block(key: str, children: list[bytes]) -> bytes:
    key_part = key.encode("utf-16-le") + b"\0\0"
    base = 6 + len(key_part)
    pad = b"\0\0" if base % 4 else b""
    tmp = b"".join(_pad4(child) for child in children)
    sublen = base + len(pad) + len(tmp)
    return struct.pack("<HHH", sublen, 0, 1) + key_part + pad + tmp


def _string_entry(key: str, value: str) -> bytes:
    clean = " ".join(value.splitlines()).replace("\0", "")
    value_len = len(clean) + 1
    key_part = key.encode("utf-16-le") + b"\0\0"
    base = 6 + len(key_part)
    pad = b"\0\0" if base % 4 else b""
    sublen = base + len(pad) + value_len * 2
    raw_val = clean.encode("utf-16-le") + b"\0\0"
    return struct.pack("<HHH", sublen, value_len, 1) + key_part + pad + raw_val


def build_version_resource(info: WindowsVersionInfo) -> bytes:
    major, minor, patch, build = info.file_version
    fixed = struct.pack(
        "<IIIIIIIIIIIII",
        0xFEEF04BD,
        0x00010000,
        (major << 16) | minor,
        (patch << 16) | build,
        (major << 16) | minor,
        (patch << 16) | build,
        0x3F,
        0,
        0x00040004,
        0x00000001,
        0,
        0,
        0,
    )
    strings = [
        ("CompanyName", info.company_name),
        ("FileDescription", info.file_description),
        ("FileVersion", info.version_string),
        ("InternalName", info.internal_name),
        ("OriginalFilename", info.original_filename),
        ("ProductName", info.product_name),
        ("ProductVersion", info.version_string),
    ]
    string_table = _container_block(
        "040904B0", [_string_entry(k, v) for k, v in strings]
    )
    string_file_info = _container_block("StringFileInfo", [string_table])
    translation = struct.pack("<HH", LANG_EN_US, CP_UTF8_UNICODE)
    tkey = "Translation".encode("utf-16-le") + b"\0\0"
    tbase = 6 + len(tkey)
    tpad = b"\0\0" if tbase % 4 else b""
    tsublen = tbase + len(tpad) + 4
    var = (
        struct.pack("<HHH", tsublen, 4, 0)
        + tkey
        + tpad
        + translation
    )
    var_file_info = _container_block("VarFileInfo", [var])
    root_key = "VS_VERSION_INFO".encode("utf-16-le") + b"\0\0"
    root_base = 6 + len(root_key)
    rpad = b"\0\0" if root_base % 4 else b""
    root_len = root_base + len(rpad) + len(fixed)
    pad2 = b"\0\0" if root_len % 4 else b""
    sublen = root_len + len(pad2) + sum(
        len(_pad4(k)) for k in (string_file_info, var_file_info)
    )
    return (
        struct.pack("<HHH", sublen, len(fixed), 0)
        + root_key
        + rpad
        + fixed
        + pad2
        + _pad4(string_file_info)
        + _pad4(var_file_info)
    )


def build_icon_resources(ico_path: Path, *, group_id: int = 1) -> tuple[bytes, list[tuple[int, bytes]]]:
    data = ico_path.read_bytes()
    if len(data) < 6:
        raise RuntimeError(f"invalid .ico file: {ico_path}")
    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or ico_type != 1 or count == 0:
        raise RuntimeError(f"invalid .ico header: {ico_path}")
    group = struct.pack("<HHH", 0, 1, count)
    images: list[tuple[int, bytes]] = []
    offset = 6
    for index in range(count):
        if offset + 16 > len(data):
            raise RuntimeError(f"truncated .ico entries: {ico_path}")
        w, h, colors, res, planes, bits, size, img_off = struct.unpack_from(
            "<BBBBHHII", data, offset
        )
        offset += 16
        if img_off + size > len(data):
            raise RuntimeError(f"truncated .ico image data: {ico_path}")
        rid = index + 1
        group += struct.pack("<BBBBHHIH", w, h, colors, res, planes, bits, size, rid)
        images.append((rid, data[img_off : img_off + size]))
    return group, images


def apply_windows_host_resources(
    exe_path: Path,
    info: WindowsVersionInfo,
    icon_path: Path | None = None,
) -> None:
    with exe_path.open("rb") as handle_file:
        if handle_file.read(2) != b"MZ":
            return
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    begin = k32.BeginUpdateResourceW
    begin.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
    begin.restype = wintypes.HANDLE
    update = k32.UpdateResourceW
    update.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.WORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    update.restype = wintypes.BOOL
    end = k32.EndUpdateResourceW
    end.argtypes = [wintypes.HANDLE, wintypes.BOOL]
    end.restype = wintypes.BOOL

    def make_res_id(value: int) -> int:
        return int(value)

    handle = begin(str(exe_path), False)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    ok = True
    error: BaseException | None = None
    try:
        version_bytes = build_version_resource(info)
        vbuf = ctypes.create_string_buffer(version_bytes)
        if not update(
            handle,
            make_res_id(RT_VERSION),
            make_res_id(1),
            LANG_EN_US,
            vbuf,
            len(version_bytes),
        ):
            ok = False
            raise ctypes.WinError(ctypes.get_last_error())
        if icon_path is not None:
            group_bytes, images = build_icon_resources(icon_path)
            gbuf = ctypes.create_string_buffer(group_bytes)
            if not update(
                handle,
                make_res_id(RT_GROUP_ICON),
                make_res_id(1),
                LANG_EN_US,
                gbuf,
                len(group_bytes),
            ):
                ok = False
                raise ctypes.WinError(ctypes.get_last_error())
            for rid, payload in images:
                ibuf = ctypes.create_string_buffer(payload)
                if not update(
                    handle,
                    make_res_id(RT_ICON),
                    make_res_id(rid),
                    LANG_EN_US,
                    ibuf,
                    len(payload),
                ):
                    ok = False
                    raise ctypes.WinError(ctypes.get_last_error())
    except BaseException as exc:
        error = exc
        raise
    finally:
        if not end(handle, not ok or error is not None):
            if error is None:
                raise ctypes.WinError(ctypes.get_last_error())
