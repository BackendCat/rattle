# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Package the locally built Linux CLI and its source library for the runner test."""
import json
import os
import runpy
import shutil
import subprocess
from pathlib import Path

package = runpy.run_path(".github/scripts/rattle_macos_package.py")
stage = Path("rattle-aarch64-linux")
stage.mkdir()
for name in ("rattle", "libantt_facade.so"):
    shutil.copy2(Path("programs") / name, stage / name)
shutil.copy2("stack/cargo-rattle/cargo-rattle", stage / "cargo-rattle")
for name in package["LIBRARIES"]:
    shutil.copytree(Path("rattle/library") / name / "src", stage / "library" / name / "src")
for name, dest in [("LICENSE", "LICENSE"), ("NOTICE", "NOTICE"), ("rattle/NOTICE", "NOTICE-rattle"),
                   ("antt/NOTICE.md", "NOTICE-antt.md")]:
    shutil.copy2(name, stage / dest)
if not package["copy_licenses"](stage):
    raise ValueError("no third-party licenses found")

# Adapted from facade_licenses in .github/scripts/rattle_macos_package.py.
manifest = Path("rattle/build/native-compiler/facade/Cargo.toml").resolve()
metadata = json.loads(subprocess.check_output(
    ["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform",
     "aarch64-unknown-linux-gnu", "--manifest-path", manifest], cwd="antt"))
nodes = {n["id"]: n for n in metadata["resolve"]["nodes"]}
todo = [metadata["resolve"]["root"]]
linked = set()
while todo:
    key = todo.pop()
    if key not in linked:
        linked.add(key)
        todo.extend(d["pkg"] for d in nodes[key]["deps"] if any(k["kind"] is None for k in d["dep_kinds"]))
licenses = stage / "licenses/rust-crates"
rows = ["# Rust dependencies of libantt_facade.so", ""]
for crate in metadata["packages"]:
    if crate["id"] not in linked or not crate["source"]:
        continue
    folder = Path(crate["manifest_path"]).parent
    name = crate["name"] + "-" + crate["version"]
    files = [f for f in folder.rglob("*") if f.is_file() and package["LICENSE_FILE"].match(f.name)
             and f.suffix not in (".rs", ".c", ".h")]
    if not files:
        raise ValueError(f"{name} has no license")
    for source in files:
        target = licenses / name / source.relative_to(folder)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    rows.append(f"- {name} ({crate['license']})")
(licenses / "README.md").write_text("\n".join(rows) + "\n")
(stage / "README.md").write_text(f"""# Rattle on ARM64 Linux

Experimental build from https://github.com/BackendCat/rattle/commit/{os.environ['GITHUB_SHA']}.
Tested on Ubuntu 24.04 ARM64 with Python 3. Programs are unproved.
No installer or system directory is needed. From the directory containing this file run

```sh
export RATTLE_COMPILER="$PWD"
export PATH="$PWD:$PATH"
cd ..
cargo-rattle new hello
cd hello
cargo-rattle run
```

Edit src/main.rt and run again. If you use Cargo, `cargo rattle` also works.
""")
