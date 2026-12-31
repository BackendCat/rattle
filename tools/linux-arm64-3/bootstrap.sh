#!/usr/bin/env bash
# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
test "$(uname -m)" = x86_64
if ! command -v bwrap; then
    sudo apt-get update
    sudo apt-get install -y bubblewrap
fi
mkdir -p "$RUNNER_TEMP/seed" rattle/build/stage1
# bootstrap.sh BASE WANTED: the new unit tests over the source of BASE have to fail, WANTED of them.
cp -rL rattle/compiler/backend/arm64/src rattle/build/before
git show "$1:rattle/compiler/backend/arm64/src/linux_runtime.rt" > rattle/build/before/linux_runtime.rt
archive="$RUNNER_TEMP/preview.tar.xz"
curl -fLsS --retry 3 -o "$archive" https://github.com/rattle-foundation/rattle/releases/download/v0.1.0-preview.4/rattle-x86_64-linux.tar.xz
echo "28c8ecdd1abdf68c17d87b962b176458b3c00cf6e19b6eb7bab692b1baa77ef8  $archive" | sha256sum -c -
tar -xJf "$archive" --strip-components=1 -C "$RUNNER_TEMP/seed" rattle-x86_64-linux/{rattle,antt}
install -m 755 "$(realpath /usr/bin/awk)" "$RUNNER_TEMP/seed/awk"
ls -l /usr/bin/awk "$(realpath /usr/bin/awk)"
sudo bwrap --die-with-parent --unshare-net --unshare-pid --unshare-ipc --unshare-uts \
    --cap-drop ALL --cap-add CAP_SETUID --cap-add CAP_SETGID --clearenv --setenv PATH /usr/bin:/bin --setenv WANTED "$2" \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --tmpfs /tmp --proc /proc --dev /dev --ro-bind "$RUNNER_TEMP/seed" /seed \
    --ro-bind "$PWD" /src --bind "$PWD/rattle/build" /src/rattle/build --chdir /src/rattle \
    setpriv --reuid "$(id -u)" --regid "$(id -g)" --clear-groups --no-new-privs \
    bash -eo pipefail -c '
        echo "$PATH"
        ls -l /seed
        export PATH=/seed:/usr/bin:/bin
        source bootstrap/steps.sh
        crates compiler/cli/bootstrap | tee build/crates | tail -n 3
        grep -qx compiler/cli/bootstrap build/crates
        python3 -B bootstrap/macos/generate_mounts.py
        python3 -B bootstrap/macos/generate_sources.py /seed/antt
        compile /seed/rattle build/stage1 compiler/cli/bootstrap
        link /seed/rattle build/stage1 bootstrap
        unit=../tools/linux-arm64-3/unit.sh
        bash $unit /seed/rattle build/stage1 build/before build/unit-before "$WANTED"
        bash $unit /seed/rattle build/stage1 compiler/backend/arm64/src build/unit-after 0
    '
file rattle/build/stage1/bootstrap

# The compiler once more, with the ARM64 calls of BASE.
mkdir -p rattle/build/stage1-before
sudo bwrap --die-with-parent --unshare-net --unshare-pid --unshare-ipc --unshare-uts \
    --cap-drop ALL --cap-add CAP_SETUID --cap-add CAP_SETGID --clearenv --setenv PATH /usr/bin:/bin \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --tmpfs /tmp --proc /proc --dev /dev --ro-bind "$RUNNER_TEMP/seed" /seed \
    --ro-bind "$PWD" /src --bind "$PWD/rattle/build" /src/rattle/build \
    --ro-bind rattle/build/before/linux_runtime.rt /src/rattle/compiler/backend/arm64/src/linux_runtime.rt --chdir /src/rattle \
    setpriv --reuid "$(id -u)" --regid "$(id -g)" --clear-groups --no-new-privs \
    bash -eo pipefail -c '
        export PATH=/seed:/usr/bin:/bin
        source bootstrap/steps.sh
        compile /seed/rattle build/stage1-before compiler/cli/bootstrap
        link /seed/rattle build/stage1-before bootstrap
    '
! cmp rattle/build/stage1/bootstrap rattle/build/stage1-before/bootstrap
