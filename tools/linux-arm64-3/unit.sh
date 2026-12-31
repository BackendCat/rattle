#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
# unit.sh COMPILER CRATES SOURCE OUT WANTED: builds the ARM64 backend at SOURCE with its tests, over the crates in the
# folder CRATES, and runs each test. It fails unless exactly WANTED of them fail. Run from rattle/.
set -euo pipefail
compiler=$1 crates=$2 source=$3 out=$4 wanted=$5
source bootstrap/steps.sh
mkdir -p "$out"
options=(--tests)
for crate in $(dependencies compiler/backend/arm64); do
    crate=$crates/$(name "$crate")
    options+=(--interface "$crate.interface" --codegen-interface "$crate.codegen-interface")
done
for kind in interface codegen-interface test-list; do
    step "$compiler" "$out" arm64_macos $kind "${options[@]}" "$source/lib.rt"
done
step "$compiler" "$out" arm64_macos object --baseline "${options[@]}" "$source/lib.rt"
options=()
for crate in "$crates"/{core,std} "$out/arm64_macos"; do
    options+=(--interface "$crate.interface" --codegen-interface "$crate.codegen-interface")
done
step "$compiler" "$out" tests object --baseline "${options[@]}" bazel/harness/plain.rt
objects=()
for crate in $(crates compiler/backend/arm64); do
    [ "$crate" = compiler/backend/arm64 ] || objects+=("$crates/$(name "$crate").object")
done
step "$compiler" "$out" tests link --unproved "${objects[@]}" "$out"/{arm64_macos,tests}.object
chmod +x "$out/tests.link"
passed=0 failed=0
while read -r id test expected _; do
    status=0
    "$out/tests.link" "$id" > "$out/said" 2>&1 || status=$?
    # The harness ends with 50 after a test returns, and a panic is an illegal instruction.
    if [ $status = "$([ "$expected" = panics ] && echo 132 || echo 50)" ]; then
        passed=$((passed + 1))
    else
        failed=$((failed + 1))
        echo "failed: $test ($status)"
        cat "$out/said"
    fi
done < "$out/arm64_macos.test-list"
echo "$source: $passed passed, $failed failed"
[ $passed -gt 0 ] && [ $failed = "$wanted" ]
