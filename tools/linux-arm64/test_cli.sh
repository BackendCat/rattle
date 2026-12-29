#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
test "$(uname -m)" = aarch64
kit=rattle-aarch64-linux
python3 -B tools/linux-arm64/pack_cli.py
tar czf "$kit.tar.gz" "$kit"
sha256sum "$kit.tar.gz"
tests=$PWD/stack/cargo-rattle/tests
work=$(mktemp -d)
tar xzf "$kit.tar.gz" -C "$work"
cd "$work"
export RATTLE_COMPILER="$work/$kit"
export PATH="$RATTLE_COMPILER:$PATH"
rattle --version
cargo-rattle new hello
cd hello
/usr/bin/time -v cargo-rattle run > first
printf 'Hello, Rattle! Twice 21 is 42.\n' | diff -u - first
cargo rattle run > second
diff -u first second
find target -type f -exec file {} + | grep 'ELF 64-bit.*ARM aarch64'
cargo-rattle run --release > release
diff -u first release
# `prove` is about x86-64 only, and a package with only x86-64 libraries must not build here.
if cargo-rattle prove 2> message; then exit 1; fi
cat message
grep 'x86_64-linux only' message
mkdir -p "$work/x86-only/std"
cp "$RATTLE_COMPILER/rattle" "$work/x86-only/"
touch "$work/x86-only/std/std.rti"
if cargo-rattle run --compiler "$work/x86-only" 2> message; then exit 1; fi
cat message
grep 'no standard library for ARM64 Linux' message
cd "$tests"
python3 -B -m unittest -v test_linux_arm64 test_build.RealCompiler
