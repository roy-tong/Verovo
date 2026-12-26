from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys

from setuptools import Distribution, setup
from setuptools.command.build_py import build_py
from setuptools.command.bdist_wheel import bdist_wheel

ROOT = Path(__file__).resolve().parent
CRATE = ROOT / "kernel-rs"


def binary_name():
    return "verovo-kernel.exe" if os.name == "nt" else "verovo-kernel"


class VerovoBuildPy(build_py):
    def run(self):
        super().run()
        if os.environ.get("VEROVO_SKIP_RUST_BUILD") == "1":
            return
        cargo = os.environ.get("CARGO") or shutil.which("cargo")
        if cargo is None:
            self.distribution._binary_built = False
            return
        subprocess.run([cargo, "build", "--release", "--manifest-path", str(CRATE / "Cargo.toml")], check=True)
        source = CRATE / "target" / "release" / binary_name()
        destination = Path(self.build_lib) / "verovo_healthcheck" / "_kernel"
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination / binary_name())


class VerovoWheel(bdist_wheel):
    def get_tag(self):
        plat = super().get_tag()[2]
        if plat.startswith("macosx") and plat.endswith("_universal2"):
            arch = "arm64" if platform.machine() == "arm64" else "x86_64"
            plat = plat[:-len("universal2")] + arch
        if plat.startswith("macosx") and plat.endswith("_arm64"):
            parts = plat.split("_")
            if len(parts) >= 3 and int(parts[1]) < 11:
                parts[1] = "11"
            plat = "_".join(parts)
        plat = os.environ.get("VEROVO_WHEEL_PLATFORM") or plat
        return ("py3", "none", plat)


class VerovoDistribution(Distribution):
    def has_ext_modules(self):
        return os.environ.get("VEROVO_SKIP_RUST_BUILD") != "1" and bool(os.environ.get("CARGO") or shutil.which("cargo"))


setup(cmdclass={"build_py": VerovoBuildPy, "bdist_wheel": VerovoWheel}, distclass=VerovoDistribution)
