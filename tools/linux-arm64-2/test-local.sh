#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
# dns/messages.rt parses a nameserver with the zone %lo. Linux numbers lo first.
set -euo pipefail
bash tools/linux-arm64-2/local.sh sh -ec 'test "$(cat /sys/class/net/lo/ifindex)" = 1'
