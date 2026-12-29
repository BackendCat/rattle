# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Build the dynamic Linux CLI with the same graph and shims as the Mac builder."""
import subprocess
from pathlib import Path

import examples as test

builder = test.build
graph = test.graph
builder.TARGET = test.ARM
work = Path("rattle/build/native-compiler").resolve()


def compile_cli():
    crates = builder.compile_graph(test.OUT / "bootstrap", "compiler/cli/rattle", work, jobs=3,
                                   target=test.ARM)
    shim = builder.run_step(test.OUT / "bootstrap", work, "compiler/antt", "shims",
                            ["--target", test.ARM, str(graph.crate_root("compiler/antt"))],
                            graph.deps_of("compiler/antt"))
    (test.OUT / "antt.shims").write_bytes(shim.read_bytes())
    builder.link_stage(test.OUT / "bootstrap", work, crates, "rattle", test.OUT / "rattle",
                       foreign_dylib="libantt_facade.so", target=test.ARM)
    test.executable(test.OUT / "rattle", test.ARM)


def native():
    ws = work / "facade"
    builder.write_facade_workspace(ws, test.OUT / "antt.shims")
    subprocess.run(["cargo", "build", "--release", "--manifest-path", ws / "Cargo.toml",
                    "--config", "profile.release.lto=false", "--config", "profile.release.codegen-units=16"],
                   cwd="antt", check=True)
    (ws / "target/release/libantt_facade.so").replace(test.OUT / "libantt_facade.so")
    cli = test.OUT / "rattle"
    test.executable(cli, test.ARM)
    subprocess.run(["readelf", "-d", cli], check=True)
    subprocess.run([cli, "--version"], check=True)
    args = []
    for c in graph.all_crates("library/std"):
        deps = [builder.crate_name(d) for d in graph.deps_of(c)]
        args.append(",".join([f"{builder.crate_name(c)}={graph.crate_root(c)}", *deps]))
    output = test.OUT / "hello"
    subprocess.run([cli, "build", "--target", test.ARM, "--unproved", "--library-crates",
                    builder.LIBRARY_CRATES, "--crate-name", "hello", "--output", output,
                    *args, "hello=rattle-aarch64-linux-unproved/hello.rt,core,std"], check=True)
    test.executable(output, test.ARM)
    result = subprocess.check_output([output])
    print(result)
    if result != b"Hello, ARM64!\n":
        raise ValueError("the CLI built a program with the wrong answer")


if __name__ == "__main__":
    compile_cli()
    native()
