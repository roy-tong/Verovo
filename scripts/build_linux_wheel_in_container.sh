#!/usr/bin/env bash
# Runs INSIDE a manylinux/musllinux container with /io mounted to the checkout root.
set -euo pipefail

# Docker may pass CARGO_BUILD_TARGET="" for native target; Cargo treats present-empty as an explicit empty target.
if [ -z "${CARGO_BUILD_TARGET:-}" ]; then
  unset CARGO_BUILD_TARGET
fi

# Return ownership of container-written workspace dirs to the host runner (also runs on failure via EXIT trap).
if [ -n "${HOST_UID:-}" ] && [ -n "${HOST_GID:-}" ]; then
  trap 'chown -R "$HOST_UID:$HOST_GID" /io/wheel-out /io/src-tree 2>/dev/null || true' EXIT
fi

export PATH="$HOME/.cargo/bin:$PATH"
if ! command -v curl >/dev/null 2>&1; then
  if command -v apk >/dev/null 2>&1; then
    apk add --no-cache curl
  elif command -v microdnf >/dev/null 2>&1; then
    microdnf install -y curl-minimal
  elif command -v dnf >/dev/null 2>&1; then
    dnf install -y curl-minimal
  fi
fi

if ! command -v cargo >/dev/null 2>&1; then
  curl -sSf https://sh.rustup.rs -o /tmp/rustup-init.sh
  if [ -n "${CARGO_BUILD_TARGET:-}" ]; then
    sh /tmp/rustup-init.sh -y --profile minimal --default-toolchain stable --target "$CARGO_BUILD_TARGET"
  else
    sh /tmp/rustup-init.sh -y --profile minimal --default-toolchain stable
  fi
  export PATH="$HOME/.cargo/bin:$PATH"
fi

PY=/opt/python/cp312-cp312/bin/python
$PY -m pip install --no-cache-dir --upgrade pip setuptools wheel build

$PY -m build --wheel --no-isolation --outdir /io/wheel-out /io/src-tree
WHEEL=$(ls /io/wheel-out/verovo-*.whl)

# Verifies tag, ELF e_machine arch and executes bundled binary (under QEMU for arm64).
$PY /io/scripts/verify_wheel_artifact.py "$WHEEL" --expect-platform "$VEROVO_WHEEL_PLATFORM" --run-binary

# Fresh venv install smoke inside the same libc environment (glibc or musl).
$PY -m venv /tmp/wheel-venv
VPY=/tmp/wheel-venv/bin/python
$VPY -m pip install --no-index --no-deps "$WHEEL"
$VPY -c "from verovo_healthcheck.full_associate_kernel import kernel_binary; assert kernel_binary()"
$VPY -c "from verovo_healthcheck import __version__; print('installed wheel version', __version__)"
