#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
test "$(uname -m)" = aarch64
kit=rattle-aarch64-linux-unproved
mkdir "$kit"
install -m755 tools/linux-arm64/rt-build programs/bootstrap "$kit/"
cp LICENSE NOTICE rattle/build/native/{core,std}.{interface,rtc} \
    rattle/build/native/{core,os,access,global,alloc,heap,std}.mir "$kit/"
cp rattle/NOTICE "$kit/NOTICE-rattle"
cp antt/NOTICE.md "$kit/NOTICE-antt.md"
python3 -B - "$kit" <<'PYTHON'
import runpy
import sys
from pathlib import Path
copy = runpy.run_path(".github/scripts/rattle_macos_package.py")["copy_licenses"]
if not copy(Path(sys.argv[1])):
    sys.exit("third-party license files missing")
PYTHON
cat > "$kit/hello.rt" <<'RT'
#![dialect(Rust)]
fn main() {
    let mut names = Vec::new();
    names.push("ARM64");
    println!("Hello, {}!", names[0]);
}
RT
tar czf "$kit.tar.gz" "$kit"
sha256sum "$kit.tar.gz"
# Smoke test exactly what a developer downloads, without the checkout as cwd.
tar xzf "$kit.tar.gz" -C "$RUNNER_TEMP"
cd "$RUNNER_TEMP"
"./$kit/rt-build" "$kit/hello.rt" hello
file hello
./hello > actual
printf 'Hello, ARM64!\n' | diff -u - actual
