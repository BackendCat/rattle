#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
# Run from the source root on x86-64 Linux. Only the two output folders and scratch are writable.
set -euo pipefail
ulimit -c 0
mkdir -p programs rattle/build
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
touch "$scratch/passwd"
mkdir "$scratch/tmp"
bwrap --die-with-parent --unshare-net --unshare-pid --unshare-ipc --unshare-uts --cap-drop ALL \
    --clearenv --setenv PATH /usr/bin:/bin --ro-bind /usr /usr --symlink usr/bin /bin \
    --ro-bind /lib /lib --ro-bind /lib64 /lib64 --proc /proc --dev /dev \
    --ro-bind /sys/class/net/lo/ifindex /sys/class/net/lo/ifindex \
    --ro-bind "$scratch/passwd" /etc/passwd --bind "$scratch/tmp" /tmp \
    --ro-bind "$PWD" /src --chdir /src --bind "$PWD/programs" /src/programs \
    --bind "$PWD/rattle/build" /src/rattle/build "$@"
