#!/usr/bin/env python3
"""Verify a built `verovo` platform wheel tag, bundled binary arch and execution.

Usage:
  python3 scripts/verify_wheel_artifact.py dist/verovo-*.whl --expect-platform manylinux_2_28_aarch64 --run-binary
  python3 scripts/verify_wheel_artifact.py dist/verovo-*.whl --expect-platform py3-none-any
"""
from __future__ import annotations

import argparse
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

X86_64_PLATFORMS = {"win_amd64", "manylinux_2_28_x86_64", "musllinux_1_2_x86_64", "macosx_10_13_x86_64"}
ARM64_PLATFORMS = {"manylinux_2_28_aarch64", "musllinux_1_2_aarch64", "macosx_11_0_arm64"}


def expected_arch_family(platform_tag: str) -> str:
    if platform_tag in ("py3-none-any", "any"):
        return "pure"
    if platform_tag in X86_64_PLATFORMS:
        return "x86_64"
    if platform_tag in ARM64_PLATFORMS:
        return "arm64"
    raise ValueError("unsupported expected platform tag: %s" % platform_tag)


def binary_arch_family(data: bytes) -> str:
    if data[:4] == b"\x7fELF":
        if len(data) < 20:
            raise ValueError("truncated ELF header")
        endian = "<" if data[5] == 1 else ">"
        machine = struct.unpack_from(endian + "H", data, 18)[0]
        if machine == 62:
            return "x86_64"
        if machine == 183:
            return "arm64"
        raise ValueError("unexpected ELF machine id: %d" % machine)
    if data[:4] in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        endian = "<" if data[:4] == b"\xcf\xfa\xed\xfe" else ">"
        cputype = struct.unpack_from(endian + "I", data, 4)[0]
        if cputype == 0x01000007:
            return "x86_64"
        if cputype == 0x0100000C:
            return "arm64"
        raise ValueError("unexpected Mach-O cputype: %x" % cputype)
    if data[:2] == b"MZ":
        pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_off:pe_off + 4] != b"PE\0\0":
            raise ValueError("invalid PE signature")
        machine = struct.unpack_from("<H", data, pe_off + 4)[0]
        if machine == 0x8664:
            return "x86_64"
        raise ValueError("unexpected PE machine: %x" % machine)
    raise ValueError("unrecognized binary format for bundled kernel")


def verify_wheel(wheel: Path, *, expect_platform: str, run_binary: bool = False) -> dict:
    expected_family = expected_arch_family(expect_platform)
    name = wheel.name
    if expected_family == "pure":
        if not name.endswith("-py3-none-any.whl"):
            raise ValueError("expected py3-none-any wheel, got %s" % name)
        with zipfile.ZipFile(wheel) as zf:
            if any(n.startswith("verovo_healthcheck/_kernel/") for n in zf.namelist()):
                raise ValueError("pure fallback wheel must not bundle native kernel binary")
        return {"wheel": name, "platform": expect_platform, "binary_arch": None, "ran": False}

    expected_suffix = "-py3-none-%s.whl" % expect_platform
    if not name.endswith(expected_suffix):
        raise ValueError("wheel %s does not match expected tag %s" % (name, expected_suffix))

    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        kernel_entries = [
            n for n in names
            if n.startswith("verovo_healthcheck/_kernel/verovo-kernel") and not n.endswith("/")
        ]
        if len(kernel_entries) != 1:
            raise ValueError("expected exactly one bundled kernel binary, found %s" % kernel_entries)
        if any("kernel-rs/target" in n or n.endswith(".pyc") for n in names):
            raise ValueError("wheel contains build cache or target artifacts")
        payload = zf.read(kernel_entries[0])

    arch = binary_arch_family(payload)
    if arch != expected_family:
        raise ValueError("binary arch %s != wheel platform family %s" % (arch, expected_family))

    ran = False
    if run_binary:
        suffix = ".exe" if expect_platform.startswith("win_") else ""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / ("verovo-kernel" + suffix)
            exe.write_bytes(payload)
            exe.chmod(0o755)
            proc = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60)
            if proc.returncode != 0:
                raise ValueError("bundled kernel failed to execute: %s %s" % (proc.stdout, proc.stderr))
            ran = True

    return {"wheel": name, "platform": expect_platform, "binary_arch": arch, "ran": ran}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel")
    parser.add_argument("--expect-platform", required=True)
    parser.add_argument("--run-binary", action="store_true")
    args = parser.parse_args(argv)
    import json
    try:
        info = verify_wheel(Path(args.wheel), expect_platform=args.expect_platform, run_binary=args.run_binary)
    except (ValueError, OSError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        print("WHEEL_VERIFY_FAIL: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(info, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
