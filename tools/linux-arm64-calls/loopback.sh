#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
# Only the loopback device exists in the new network namespace.
set -euo pipefail
sudo unshare --net bash -ec '
  ip link set lo up
  exec setpriv --reuid "$1" --regid "$2" --clear-groups --no-new-privs \
    env -i PATH=/usr/bin:/bin python3 -Bu tools/linux-arm64-calls/measure.py "$3"
' -- "$(id -u)" "$(id -g)" "$1"
