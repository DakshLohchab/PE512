#!/usr/bin/env bash
# Project-local Linux toolchain. Run from the repository root.
set -euo pipefail
for tool in python3 make perl g++; do command -v "$tool" >/dev/null; done
python3 -m venv .venv
.venv/bin/python -m pip install -r verification/requirements.txt
if ! command -v iverilog >/dev/null || ! command -v vvp >/dev/null; then
    if [[ $(uname -sm) != "Linux x86_64" ]]; then
        echo "Install Icarus Verilog 12 or newer on PATH." >&2
        exit 1
    fi
    mkdir -p .tools
    curl -fsSL --retry 3 https://deb.debian.org/debian/pool/main/i/iverilog/iverilog_12.0-2+b1_amd64.deb -o .tools/iv.deb
    echo 'febe027d2d3f5a7e570844d55758339ab5490acc09f404f214a8719d89d07056  .tools/iv.deb' | sha256sum -c -
    dpkg-deb -x .tools/iv.deb .tools
    # Relocated Debian binaries look for ivl relative to usr/bin.
    ln -sfn lib/x86_64-linux-gnu .tools/usr/x86_64-linux-gnu
fi
