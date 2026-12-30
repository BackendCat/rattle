#!/usr/bin/env bash
# List the system calls that `library` declares and the ARM64 Linux backend does not know. Run it in a Rattle checkout.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)/rattle"

std() { git grep -hoP '^\s*#\[system_call = "\K\w+' -- library ':!*.windows.rt' ':!*.arm64-macos.rt' | sort -u; }

known() {
  sed -n '/^fn lookup_direct_syscall/,/^        _ => {/p' compiler/backend/arm64/src/linux_runtime.rt |
    grep -P '=>|starts_with' | grep -oP '"\K\w+(?=")' | sort -u
}

prefixes=$(known | grep '_$' | paste -sd '|')
comm -23 <(std) <(known) | grep -vP "^($prefixes)"
