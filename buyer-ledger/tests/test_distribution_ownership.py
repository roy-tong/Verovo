"""The Buyer Ledger has one file owner across Verovo distributions.

Covers both static pyproject ownership guards and real wheel/venv lifecycle
acceptance tests (co-install, module & console script ownership, uninstalling
either distribution, and upgrading from a legacy overlapping wheel).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVO_LAB = ROOT.parent.parent / "ovo-lab"


def _version_key(value: str) -> tuple:
    parts = []
    for piece in re.split(r"[.\-+]", value):
        parts.append((0, int(piece)) if piece.isdigit() else (1, piece))
    return tuple(parts)


def _released_compat_versions() -> list:
    document = json.loads((ROOT / "buyer-ledger" / "compat-releases.json")
                          .read_text(encoding="utf-8"))
    return [str(item) for item in document["released_versions"]]


def _run(cmd, *, cwd=None):
    # The suite itself may run with PYTHONPATH="." (family CI). A child venv
    # must not inherit the source tree, or its egg-info is discovered as an
    # installed distribution and the ownership check sees a phantom owner.
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, env=env)


def _venv_bin(venv_dir: Path, name: str) -> str:
    subdir = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    return str(venv_dir / subdir / (name + suffix))


def _make_legacy_overlapping_wheel(out_dir: Path, version: str = "1.9.0") -> Path:
    """Build a synthetic legacy verovo-buyer-ledger wheel that used to own buyer_ledger."""
    wheel_path = out_dir / f"verovo_buyer_ledger-{version}-py3-none-any.whl"
    dist_info = f"verovo_buyer_ledger-{version}.dist-info"
    with zipfile.ZipFile(wheel_path, "w") as zf:
        zf.writestr("buyer_ledger/__init__.py", '__version__ = "1.9.0-legacy"\n')
        zf.writestr(
            f"{dist_info}/METADATA",
            f"Metadata-Version: 2.1\nName: verovo-buyer-ledger\nVersion: {version}\n",
        )
        zf.writestr(
            f"{dist_info}/WHEEL",
            "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        zf.writestr(
            f"{dist_info}/RECORD",
            f"buyer_ledger/__init__.py,,\n{dist_info}/METADATA,,\n{dist_info}/WHEEL,,\n{dist_info}/RECORD,,\n",
        )
    return wheel_path


class DistributionOwnershipTest(unittest.TestCase):
    def test_compat_distribution_ships_no_buyer_ledger_files_or_scripts(self):
        text = (ROOT / "buyer-ledger" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("name = \"verovo-buyer-ledger\"", text)
        self.assertIn("packages = []", text)
        self.assertNotIn("packages = [\"buyer_ledger\"]", text)
        self.assertNotIn("buyer_ledger = \"buyer-ledger/buyer_ledger\"", text)
        self.assertNotIn("[project.scripts]", text)
        self.assertIn("verovo>=1.9.1", text)

    def test_unified_distribution_owns_the_module_and_entry_point(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("\"buyer_ledger\"", text)
        self.assertIn("buyer_ledger = \"buyer-ledger/buyer_ledger\"", text)
        self.assertIn("verovo-ledger = \"buyer_ledger.cli:main\"", text)

    def test_compat_version_tracks_unified_release_and_sorts_above_history(self):
        health = (ROOT / "healthcheck" / "verovo_healthcheck" / "__init__.py") \
            .read_text(encoding="utf-8")
        expected = re.search(r'^__version__\s*=\s*"([^"]+)"', health, re.M).group(1)

        import buyer_ledger

        self.assertEqual(expected, buyer_ledger.__version__)
        pyproject = (ROOT / "buyer-ledger" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = {attr = "buyer_ledger.__version__"}', pyproject)
        current = _version_key(expected)
        for version in _released_compat_versions():
            self.assertGreater(
                current, _version_key(version),
                "compatibility distribution version %s must sort above historical %s"
                % (expected, version),
            )

    def test_real_wheel_coinstall_uninstall_and_upgrade_from_legacy_overlap(self):
        with tempfile.TemporaryDirectory(prefix="verovo-ownership-") as tmp:
            tmp_path = Path(tmp)
            wheelhouse = tmp_path / "wheels"
            wheelhouse.mkdir()

            # Build real wheels offline using local build tools
            build_targets = [ROOT, ROOT / "buyer-ledger"]
            if OVO_LAB.is_dir():
                build_targets.insert(0, OVO_LAB)
            for target in build_targets:
                res = _run(
                    [sys.executable, "-m", "pip", "wheel", str(target),
                     "--no-deps", "--no-build-isolation", "--no-cache-dir",
                     "-w", str(wheelhouse)]
                )
                if res.returncode != 0:
                    self.skipTest(f"local offline wheel build unavailable: {res.stderr.strip()[:200]}")

            verovo_whl = next(wheelhouse.glob("verovo-[0-9]*.whl"))
            compat_whl = next(wheelhouse.glob("verovo_buyer_ledger-*.whl"))
            legacy_versions = _released_compat_versions()
            legacy_dir = tmp_path / "legacy"
            legacy_dir.mkdir()
            for legacy_version in legacy_versions:
                self.assertGreater(
                    _version_key(compat_whl.name.split("-")[1]),
                    _version_key(legacy_version),
                    "the built compatibility wheel must upgrade the legacy overlapping wheel %s"
                    % legacy_version,
                )

            # Verify compat wheel itself carries zero buyer_ledger/*.py files
            with zipfile.ZipFile(compat_whl) as zf:
                bl_files = [n for n in zf.namelist() if n.startswith("buyer_ledger/")]
                self.assertEqual([], bl_files, f"compat wheel must not own buyer_ledger files: {bl_files}")

            env_dir = tmp_path / "venv"
            venv.create(env_dir, with_pip=True)
            vpy = _venv_bin(env_dir, "python")
            vledger = _venv_bin(env_dir, "verovo-ledger")

            if not OVO_LAB.is_dir():
                # Standalone checkout: the shared layer comes from the package index.
                r = _run([vpy, "-m", "pip", "install", "ovo-lab>=1.1.1"])
                self.assertEqual(0, r.returncode, r.stderr)

            # 1) Upgrade from every historical overlapping wheel, then assert a
            #    single distribution owner for buyer_ledger and a working CLI.
            for legacy_version in legacy_versions:
                legacy_whl = _make_legacy_overlapping_wheel(legacy_dir, legacy_version)
                r = _run([vpy, "-m", "pip", "install", "--no-index", "--no-deps", str(legacy_whl)])
                self.assertEqual(0, r.returncode, r.stderr)
                install_args = [
                    vpy, "-m", "pip", "install", "--no-index", "--find-links", str(wheelhouse),
                    "--upgrade", str(verovo_whl), str(compat_whl),
                ]
                if not OVO_LAB.is_dir():
                    install_args.insert(4, "--no-deps")
                r = _run(install_args)
                self.assertEqual(0, r.returncode, r.stderr + r.stdout)

                # 2) Assert single distribution owner for buyer_ledger and valid CLI (Python 3.9+ safe)
                check = _run([
                    vpy, "-c",
                    "import importlib.metadata as m, buyer_ledger; "
                    "owners = sorted({d.metadata['Name'] for d in m.distributions() "
                    "if any(str(f).startswith('buyer_ledger/') for f in (d.files or ()))}); "
                    "assert owners == ['verovo'], owners; "
                    "eps = sorted({d.metadata['Name'] for d in m.distributions() "
                    "for e in d.entry_points if e.group == 'console_scripts' and e.name == 'verovo-ledger'}); "
                    "assert eps == ['verovo'], eps; "
                    "print(buyer_ledger.__file__)",
                ])
                self.assertEqual(0, check.returncode, check.stderr + check.stdout)
                cli_ok = _run([vledger, "contract"])
                self.assertEqual(0, cli_ok.returncode, cli_ok.stderr)

            # 3) Uninstall verovo-buyer-ledger -> buyer_ledger & verovo-ledger must stay intact
            un1 = _run([vpy, "-m", "pip", "uninstall", "-y", "verovo-buyer-ledger"])
            self.assertEqual(0, un1.returncode, un1.stderr)
            still_ok = _run([vpy, "-c", "import buyer_ledger; assert buyer_ledger.__file__"])
            self.assertEqual(0, still_ok.returncode, still_ok.stderr)
            self.assertEqual(0, _run([vledger, "contract"]).returncode)

            # 4) Reinstall compat, then uninstall verovo -> pip check must flag missing dependency
            r2 = _run([vpy, "-m", "pip", "install", "--no-index", "--no-deps", str(compat_whl)])
            self.assertEqual(0, r2.returncode, r2.stderr)
            un2 = _run([vpy, "-m", "pip", "uninstall", "-y", "verovo"])
            self.assertEqual(0, un2.returncode, un2.stderr)
            pip_chk = _run([vpy, "-m", "pip", "check"])
            self.assertNotEqual(0, pip_chk.returncode, "pip check must flag broken verovo-buyer-ledger after removing verovo")
            self.assertIn("verovo", (pip_chk.stdout + pip_chk.stderr).lower())


if __name__ == "__main__":
    unittest.main()
