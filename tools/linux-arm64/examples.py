# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Compare Linux programs on two real runners, including their failure modes."""
import json
import os
import platform
import resource
import select
import shutil
import signal
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("rattle/bootstrap/macos").resolve()))
import build_rattle as build
import generate_sources as graph

ARM = "aarch64-linux"
X86 = "x86_64-linux"
OUT = Path("programs").resolve()
HOST = Path("rattle/build/stage1/bootstrap").resolve()
FIRST = Path("rattle/tests/first_programs")
PROBES = {
    "files": ('\n'.join([
        'std::fs::write("roundtrip", "rattle").unwrap();',
        'let data = std::fs::read_to_string("roundtrip").unwrap();',
        'std::fs::remove_file("roundtrip").unwrap();',
        'println!("{data}");']), "rattle"),
    "threads": ('let t = std::thread::spawn(|| 6 * 7); println!("{}", t.join().unwrap());', "42"),
    "clock": ("""
        let delay = std::time::Duration::from_millis(10);
        let start = std::time::Instant::now();
        std::thread::sleep(delay);
        println!("{}", start.elapsed() >= delay);
    """, "true"),
    "udp": ("""
        let a = std::net::UdpSocket::bind("127.0.0.1:0").unwrap();
        let b = std::net::UdpSocket::bind("127.0.0.1:0").unwrap();
        a.send_to(b"ok", b.local_addr().unwrap()).unwrap();
        let mut data = [0u8; 2];
        let (n, from) = b.recv_from(&mut data).unwrap();
        println!("{} {} {} {}", n, data[0], data[1], from == a.local_addr().unwrap());
    """, "2 111 107 true"),
    "floats": ("""
        let value = "1.25".parse::<f64>().unwrap();
        println!("{}", value * 4.0 + 0.5);
    """, "5.5"),
    "message": ('panic!("linux arm panic test");', ""),
}


# The dependency lists in BackendCat/claimloss's BUILD.bazel files.
CLAIM = Path("claimloss").resolve()
CLAIM_LIBS = [
    ("claims", ".", []), ("grammar", "grammar", []),
    ("document", "document", ["grammar"]),
    ("coilson", "third_party/coilson", []),
    ("strict", "strict", ["coilson"]),
]
CLAIM_DEPS = ["claims", "document", "strict", "coilson"]
CLAIM_ARGS = ["--inventory", "examples/monitoring.json", "namespace", "monitoring"]


def compile_claim_libs(compiler, work, target, step, options):
    for name, subdir, dependencies in CLAIM_LIBS:
        args = ["--checks", name, str(CLAIM / subdir / "src/lib.rt")]
        deps = ["library/core", "library/std", *dependencies]
        flags = ["--target", target, "--codegen-output", str(work / (name + ".rtc"))]
        build.run_step(compiler, work, name, "interface", flags + args, deps)
        build.run_step(compiler, work, name, step, options + args, deps)
    return [name for name, _, _ in CLAIM_LIBS]

def cases():
    # The README truncates the generated kubectl command. Check its entire
    # preceding text, then compare the full output across all three builds.
    sample = (CLAIM / "README.md").read_text().split("$ ./claimloss --inventory monitoring.json namespace monitoring\n", 1)[1]
    yield "claimloss", CLAIM / "cli/src/main.rt", sample.split("[...", 1)[0].encode(), False
    for folder in sorted(FIRST.iterdir()):
        if folder.is_dir():
            panics = "status = PANICKED" in (folder / "BUILD.bazel").read_text()
            yield folder.name, folder / "src/main.rt", (folder / "expected.txt").read_bytes(), panics
    folder = Path("rattle/library/std/tests/system/signals")
    yield "signals", folder / "src/main.rt", (folder / "expected.txt").read_bytes(), False
    for name, (code, expected) in PROBES.items():
        source = OUT / (name + ".rt")
        if sys.argv[1] == "cross":
            source.write_text("#![dialect(Rust)]\nfn main() {\n" + code + "\n}\n")
        yield name, source, (expected + "\n").encode() if expected else b"", name == "message"


def executable(path, target):
    with path.open("rb") as stream:
        header = stream.read(20)
    if header[:6] != b"\x7fELF\x02\x01" or int.from_bytes(header[18:20], "little") != (183 if target == ARM else 62):
        raise ValueError(f"wrong ELF machine for {path}")
    path.chmod(0o755)


def compile_examples(compiler, target, dest, inputs):
    work = Path("rattle/build", dest.name).resolve()
    work.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    arm = target == ARM
    step = "mir" if arm else "object"
    options = ["--target", target] if arm else ["--baseline"]
    libraries = graph.all_crates("library/std")
    for crate in libraries:
        flags = ["--target", target, "--codegen-output", str(work / (build.crate_name(crate) + ".rtc"))]
        args = [str(graph.crate_root(crate))]
        build.run_step(compiler, work, crate, "interface", flags + args, graph.deps_of(crate))
        build.run_step(compiler, work, crate, step, options + args, graph.deps_of(crate))
        print(dest.name, crate)
    errors = {}
    for name, source in inputs.items():
        try:
            deps = ["library/core", "library/std"]
            units = libraries + [name]
            if name == "claimloss":
                deps.extend(CLAIM_DEPS)
                units = libraries + compile_claim_libs(compiler, work, target, step, options) + [name]
            build.run_step(compiler, work, name, step, [*options, "--checks", name, str(source.resolve())], deps)
            if arm:
                build.link_stage(compiler, work, units, name, dest / name, target=target)
            else:
                objects = [work / (build.crate_name(c) + ".object") for c in units]
                subprocess.run([compiler, "link", "--unproved", "--library-crates", build.LIBRARY_CRATES,
                                "--crate-name", name, "--output", dest / name, *objects], check=True)
            executable(dest / name, target)
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            errors[name] = str(exc)
            print(name, exc)
    return errors


def run(binary, name, expected, panics, target):
    executable(binary, target)
    cmd = [binary]
    if name == "claimloss":
        # The public command normalises the namespace and kind before exec.
        kit = binary.parent / "inventory-test"
        kit.mkdir()
        shutil.copy2(CLAIM / "claimloss", kit / "claimloss")
        (kit / "claimloss-core").symlink_to(binary.resolve())
        cmd = [sys.executable, "-I", kit / "claimloss", *CLAIM_ARGS]
    with subprocess.Popen(cmd, cwd=CLAIM if name == "claimloss" else None, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            prefix = b""
            if name == "signals":
                if not select.select([child.stdout], [], [], 10)[0]:
                    raise TimeoutError("no signal readiness")
                prefix = os.read(child.stdout.fileno(), 4096)
                if prefix != b"ready\n":
                    raise ValueError(f"unexpected signal readiness {prefix!r}")
                child.send_signal(signal.SIGTERM)
            out, err = child.communicate(timeout=15)
        except Exception:
            child.kill()
            child.wait()
            raise
    out = prefix + out
    status = 128 - child.returncode if child.returncode < 0 else child.returncode
    good = status == (132 if panics else 0) and out == expected
    if name == "claimloss":
        good = child.returncode == 2 and out.startswith(expected) and not err
    if name == "message":
        good = good and b"linux arm panic test" in err
    return dict(ok=good, status=child.returncode, stdout=out.hex(), stderr=err.hex())


def measure(folder, target, errors):
    result = {}
    for name, _, expected, panics in cases():
        if name in errors:
            result[name] = dict(build_error=errors[name])
            continue
        try:
            row = run(folder / name, name, expected, panics, target)
        except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired) as exc:
            row = dict(run_error=str(exc))
        result[name] = row
        print(folder.name, name, row.get("status"), row.get("ok"), str(row)[:200] if not row.get("ok") else "")
    return result


def cross(inputs):
    assert platform.machine() == "x86_64"
    x86 = Path("x86").resolve()
    errors = compile_examples(HOST, X86, x86, inputs)
    answers = measure(x86, X86, errors)
    (OUT / "x86.json").write_text(json.dumps(answers))
    errors = compile_examples(HOST, ARM, OUT / "arm", inputs)
    (OUT / "errors.json").write_text(json.dumps(errors))
    # Build the small compiler itself. Use the Linux host name in cli's version string.
    build.TARGET = ARM
    work = Path("rattle/build/native-compiler").resolve()
    try:
        crates = build.compile_graph(HOST, "compiler/cli/bootstrap", work, jobs=3, target=ARM)
        build.link_stage(HOST, work, crates, "bootstrap", OUT / "bootstrap", target=ARM)
        executable(OUT / "bootstrap", ARM)
    except (RuntimeError, OSError, ValueError) as exc:
        # Still run every cross-built ELF. The ARM job reports this as a failure.
        print(exc)
        (OUT / "native-error.txt").write_text(str(exc))


def compare(inputs):
    assert platform.machine() == "aarch64"
    reference = json.loads((OUT / "x86.json").read_text())
    arm = measure(OUT / "arm", ARM, json.loads((OUT / "errors.json").read_text()))
    results = {"x86": reference, "arm": arm}
    Path("answers.json").write_text(json.dumps(results))
    if (OUT / "native-error.txt").exists():
        raise RuntimeError((OUT / "native-error.txt").read_text())
    executable(OUT / "bootstrap", ARM)
    native = Path("native").resolve()
    errors = compile_examples(OUT / "bootstrap", ARM, native, inputs)
    results["native"] = measure(native, ARM, errors)
    Path("answers.json").write_text(json.dumps(results))
    failures = []
    for name in inputs:
        if not reference[name].get("ok") or reference[name] != arm[name] or arm[name] != results["native"][name]:
            failures.append(name)
    print("different or failed:", failures)
    return int(bool(failures))


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    OUT.mkdir(exist_ok=True)
    sources = {name: source for name, source, _, _ in cases()}
    assert len(sources) == 44
    sys.exit({"cross": cross, "run": compare}[sys.argv[1]](sources))
