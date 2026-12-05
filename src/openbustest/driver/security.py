#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通过 ctypes 调用 SecKey.dll 导出的 GenerateKeyEx。
"""

import os
import platform
import sys
from ctypes import (
    CDLL,
    POINTER,
    byref,
    c_char_p,
    c_int,
    c_uint8,
    c_uint32,
)
from pathlib import Path
from typing import Optional, Tuple

_lib: Optional[CDLL] = None
_loaded_path: Optional[str] = None
_dll_dir_handles = []


def _lib_name() -> str:
    return "SecKey.dll"


def _platform_dist_subdir() -> str:
    return "%s-%s" % (platform.system().lower(), platform.machine().lower())


def _resolve_candidate(path: str, name: str) -> str:
    expanded = os.path.expanduser(path)
    if os.path.isdir(expanded):
        direct = os.path.join(expanded, name)
        if os.path.isfile(direct):
            return direct
        for sub in (
            os.path.join(expanded, "dist", _platform_dist_subdir(), name),
            os.path.join(expanded, "target", "release", name),
        ):
            if os.path.isfile(sub):
                return sub
        return direct
    return expanded


def _candidate_paths() -> list[str]:
    name = _lib_name()
    env = os.environ.get("SEC_KEY_DLL", "").strip()
    if env:
        return [_resolve_candidate(env, name)]
    here = os.path.dirname(os.path.abspath(__file__))
    pkg_root = os.path.abspath(os.path.join(here, ".."))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    sibling_repo = os.path.abspath(os.path.join(repo_root, "..", "preset_rs"))
    candidates = [
        os.path.join(repo_root, name),
        os.path.join(os.getcwd(), name),
        os.path.join(pkg_root, name),
        os.path.join(here, name),
        os.path.join(sibling_repo, "dist", _platform_dist_subdir(), name),
        os.path.join(sibling_repo, "target", "release", name),
        name,
    ]
    unique = []
    seen = set()
    for p in candidates:
        key = os.path.normcase(os.path.abspath(p)) if os.path.dirname(p) else p
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def find_security_dll(path: Optional[str] = None) -> Path:
    name = _lib_name()
    paths = [_resolve_candidate(path, name)] if path else _candidate_paths()
    for p in paths:
        if os.path.isfile(p):
            return Path(os.path.abspath(p))
    return Path(paths[0])


def load(path: Optional[str] = None) -> CDLL:
    """Load SecKey.dll (path, else $SEC_KEY_DLL, else MCP root / cwd / package dir / PATH)."""
    global _lib, _loaded_path
    name = _lib_name()
    paths = [_resolve_candidate(path, name)] if path else _candidate_paths()
    errors = []
    loaded_lib = None
    loaded_from = None
    for p in paths:
        is_file = os.path.isfile(p)
        if not is_file and os.path.dirname(p):
            errors.append("%s: not found" % p)
            continue
        target = os.path.abspath(p) if is_file else p
        if is_file and sys.platform == "win32":
            dll_dir = os.path.dirname(target)
            if hasattr(os, "add_dll_directory"):
                _dll_dir_handles.append(os.add_dll_directory(dll_dir))
            path_entries = [
                os.path.normcase(e)
                for e in os.environ.get("PATH", "").split(os.pathsep)
                if e
            ]
            if os.path.normcase(dll_dir) not in path_entries:
                os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")
        try:
            loaded_lib = CDLL(target)
            loaded_from = target
            break
        except OSError as e:
            errors.append("%s: %s" % (p, e))
    if loaded_lib is None:
        raise OSError(
            "cannot load SecKey.dll (64/32-bit must match Python):\n  "
            + "\n  ".join(errors)
        )

    loaded_lib.GenerateKeyEx.argtypes = [
        POINTER(c_uint8),
        c_uint32,
        c_uint32,
        c_char_p,
        POINTER(c_uint8),
        c_uint32,
        POINTER(c_uint32),
    ]
    loaded_lib.GenerateKeyEx.restype = c_int
    _lib = loaded_lib
    _loaded_path = loaded_from
    return loaded_lib


def lib(path: Optional[str] = None) -> CDLL:
    """Raw ctypes library with GenerateKeyEx prototype set; loads on first use."""
    if path is not None:
        return load(path)
    return _lib or load()


def _load_seclib(path: Optional[str] = None) -> CDLL:
    return lib(path)


def generate_key_ex(
    seed_bytes: bytes,
    security_level: int,
    variant: Optional[str] = None,
    key_buffer_size: int = 64,
    dll_path: Optional[str] = None,
) -> Tuple[int, bytes, int]:
    """
    调用 GenerateKeyEx。

    seed_bytes: 种子字节（长度需与 iSeedArraySize 一致，且 > 0）
    security_level: 安全访问等级（如 0x01、0x11 等）
    variant: 对应 ipVariant；None 时传空串，非 None 时按 UTF-8 传递
    key_buffer_size: iopKeyArray 接收缓冲区最大容量（字节数，需 >= 1，实际密钥长度由 DLL 返回的 actual_size 决定）
    dll_path: 可选，指定 SecKey.dll 路径或所在目录

    返回: (返回码 int, 实际密钥 bytes, 实际长度 int)
    """
    if not seed_bytes:
        raise ValueError("seed_bytes 不能为空")
    if key_buffer_size < 1:
        raise ValueError("key_buffer_size 至少为 1")

    seclib = _load_seclib(dll_path)

    n = len(seed_bytes)
    seed = (c_uint8 * n)(*seed_bytes)
    key_out = (c_uint8 * key_buffer_size)()
    actual_size = c_uint32(0)

    # 默认传 1 字节空串，而不是 NULL
    ip_variant = c_char_p(b"") if variant is None else c_char_p(variant.encode("utf-8"))

    ret = seclib.GenerateKeyEx(
        seed,
        c_uint32(n),
        c_uint32(security_level),
        ip_variant,
        key_out,
        c_uint32(key_buffer_size),
        byref(actual_size),
    )
    if ret != 0 or actual_size.value == 0:
        return ret, b"", int(actual_size.value)

    m = int(actual_size.value)
    if m > key_buffer_size:
        raise RuntimeError(
            f"GenerateKeyEx 返回密钥长度 {m} 超过缓冲区大小 {key_buffer_size}"
        )
    return ret, bytes(key_out[:m]), m


def generate_key(
    seed_bytes: bytes,
    security_level: int,
    variant: Optional[str] = None,
    key_buffer_size: int = 64,
    dll_path: Optional[str] = None,
) -> bytes:
    """调用原生安全算法生成密钥（实际长度由 DLL 的 GenerateKeyEx 输出决定）。"""
    ret, key, _ = generate_key_ex(
        seed_bytes,
        security_level,
        variant=variant,
        key_buffer_size=key_buffer_size,
        dll_path=dll_path,
    )
    if ret != 0 or not key:
        raise RuntimeError(f"GenerateKeyEx失败: ret={ret}")
    return key
