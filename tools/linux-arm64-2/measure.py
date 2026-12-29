# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Run from the repository root. Keep every result, even following a failed case."""
import json
import os
import platform
import re
import resource
import select
import shlex
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, 'rattle/bootstrap/macos')
import build_rattle as build
import generate_sources as graph

X86, ARM = 'x86_64-linux', 'aarch64-linux'
HOST = Path('rattle/build/stage1/bootstrap').resolve()
OUT = Path('programs').resolve()
SYSTEM = Path('rattle/library/std/tests/system')
STD = graph.all_crates('library/std')
LIBS = [build.crate_name(c) for c in STD]
STACK = {'json': 115, 'http': 83}
BASE = ['core', 'std']
EXTRA = ['core', 'alloc', 'std']
TOOLS = Path(__file__).resolve().parent


def targets():
    for file in sorted(SYSTEM.glob('*/BUILD.bazel')):
        for kind, block in re.findall(r'^(program_test|rattle_library)\(\n(.*?)^\)', file.read_text(), re.M | re.S):
            attrs = dict(re.findall(r'^    (\w+) = "([^"]+)",', block, re.M))
            name = attrs['name']
            if kind == 'rattle_library':
                yield name, file.parent / 'src/lib.rt', None, BASE
            else:
                src = file.parent / attrs['root'] if 'root' in attrs else next(file.parent.glob('src/main.r*'))
                expected = (file.parent / attrs['output']).read_bytes() if 'output' in attrs else b''
                yield name, src, expected, BASE
    yield 'head', Path('stack/http/src/head.rt'), None, BASE
    for name in ('chunked', 'framing'):
        yield name, Path(f'stack/http/{name}/src/{name}.rt'), None, BASE + ['head']
    for name in STACK:
        yield name, Path(f'stack/{name}/src/lib.rs'), None, EXTRA


def item_id(path):
    # bootstrap has no test-list. This is ItemId::root/child in compiler/base/src/item.rt.
    value = 0xcbf29ce484222325
    for part in path.split('::'):
        for byte in part.encode() + b'\xff':
            value = ((value ^ byte) * 0x100000001b3) & 0xffffffffffffffff
    return f'{value:016x}'


def inventory():
    result = {}
    for name, count in STACK.items():
        lines = subprocess.check_output([OUT / 'rust' / (name + '-tests'), '--list'], text=True)
        paths = [name + '::' + line[:-6] for line in lines.splitlines() if line.endswith(': test')]
        assert len(paths) == count == len(set(paths))
        result[name] = {p: item_id(p) for p in paths}
        assert len(set(result[name].values())) == count
    return result


def elf(path, target):
    with path.open('rb') as f:
        h = f.read(64)
    if (len(h) != 64 or h[:7] != b'\x7fELF\x02\x01\x01' or
            int.from_bytes(h[16:18], 'little') not in (2, 3) or
            int.from_bytes(h[18:20], 'little') != (183 if target == ARM else 62) or
            not int.from_bytes(h[24:32], 'little')):
        raise ValueError(f'wrong ELF: {path}')
    path.chmod(0o755)


def command(cmd):
    print(shlex.join(map(str, cmd)))
    p = subprocess.run(cmd, capture_output=True, timeout=300)
    if p.returncode:
        raise RuntimeError(f'{p.returncode}: {(p.stdout + p.stderr).decode(errors="replace")}')


def compile_all(compiler, target, label, tests):
    dest = OUT / label
    dest.mkdir(exist_ok=True)
    work = Path('rattle/build', 'cases-' + label).resolve()
    work.mkdir(parents=True, exist_ok=True)
    arm = target == ARM
    step = 'mir' if arm else 'object'
    flags = ['--target', target]
    common = ['--library-crates', build.LIBRARY_CRATES]
    rows = {}

    def unit(name, src, deps, *, library=True, testing=False, standard=False):
        args = [*common, '--crate-name', name]
        if not standard:
            args += ['--checks', name]
        if testing:
            args += ['--tests']
        for dep in deps:
            args += ['--interface', work / (dep + '.interface'), '--codegen-interface', work / (dep + '.rtc')]
        if library:
            command([compiler, 'interface', *flags, *args, '--output', work / (name + '.interface'),
                     '--codegen-output', work / (name + '.rtc'), src])
        command([compiler, step, *(flags if arm else ['--baseline']), *args,
                 '--output', work / (name + '.' + step), src])

    def link(name, deps):
        program = dest / name
        files = [work / (c + '.' + step) for c in LIBS + deps + [name]]
        command([compiler, 'arm64-link' if arm else 'link', '--unproved', *(flags if arm else []),
                 *common, '--crate-name', name, '--output', program, *files])
        elf(program, target)
        return {'built': True, 'machine': target}

    for c in STD:
        unit(build.crate_name(c), graph.crate_root(c), [build.crate_name(d) for d in graph.deps_of(c)], standard=True)
    for name, src, expected, deps in targets():
        try:
            unit(name, src, deps, library=expected is None)
            rows[name] = link(name, []) if expected is not None else {'built': True, 'format': step}
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(name, error)
            rows[name] = {'build_error': str(error)}
    for name, cases in tests.items():
        try:
            root = Path('stack/http/test_root.rs' if name == 'http' else 'stack/json/src/lib.rs')
            unit(name, root, EXTRA, testing=True)
            # The only test attributes in these two crates are ordinary #[test].
            # Match every exported decimal id, including any absent from rustc's listing.
            interface = (work / (name + '.interface')).read_bytes()
            exported = {int(n) for n in re.findall(rb'__test_([0-9]+)', interface)}
            wanted = {int(n, 16) for n in cases.values()}
            if exported != wanted:
                raise ValueError(f'{name} test ids: missing {wanted-exported}, extra {exported-wanted}')
            harness = name + '_tests'
            unit(harness, Path('rattle/bazel/harness/plain.rt'), EXTRA + [name], library=False)
            info = link(harness, [name])
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(name, error)
            info = {'build_error': str(error)}
        for path in cases:
            rows[path] = info.copy()
    return rows


def limits(name):
    if name == 'no_descriptors':
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    else:
        resource.setrlimit(resource.RLIMIT_STACK, (8192 * 1024, 8192 * 1024))


def run_one(binary, target, name, test_id=None):
    elf(binary, target)
    with tempfile.TemporaryDirectory() as scratch:
        cmd = [binary, test_id or scratch]
        with subprocess.Popen(cmd, cwd='rattle', stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True, env={'PATH': '/usr/bin:/bin'},
                              preexec_fn=lambda: limits(name)) as child:
            prefix = b''
            try:
                if name == 'signals':
                    if not select.select([child.stdout], [], [], 10)[0]:
                        raise TimeoutError('no readiness line')
                    prefix = os.read(child.stdout.fileno(), 4096)
                    if prefix == b'ready\n':
                        child.send_signal(signal.SIGTERM)
                out, err = child.communicate(timeout=60)
            except (TimeoutError, subprocess.TimeoutExpired):
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                out, err = child.communicate()
                return dict(timeout=True, status=child.returncode, stdout=(prefix + out).hex(), stderr=err.hex())
    return dict(status=child.returncode, stdout=(prefix + out).hex(), stderr=err.hex())


def measure(label, target, rows, tests):
    tasks = {name: (name, None, expected) for name, _, expected, _ in targets() if expected is not None}
    for crate, cases in tests.items():
        for path, ident in cases.items():
            tasks[path] = (crate + '_tests', ident, b'')
    for name, (program, ident, expected) in tasks.items():
        row = rows[name]
        if 'build_error' in row:
            continue
        try:
            row.update(run_one(OUT / label / program, target, name, ident))
            row['ok'] = ('timeout' not in row and row.get('status') == (50 if ident else 0)
                         and row['stdout'] == expected.hex() and (not ident or row['stderr'] == ''))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            row.update(run_error=str(error), ok=False)
        print(label, name, row.get('status'), row['ok'])
    return rows


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def compare(results):
    ref = results['x86']
    failures = []
    if len(ref) != 32 + sum(STACK.values()):
        failures.append('incomplete reference')
    for name in sorted(set().union(*results.values())):
        rows = [group.get(name, {}) for group in results.values()]
        same = all(all(row.get(k) == ref.get(name, {}).get(k) for k in ('stdout', 'stderr', 'status'))
                   for row in rows)
        if not same or not all(row.get('built') and row.get('ok', 'format' in row) for row in rows):
            failures.append(name)
    print('failed or different:', failures)
    return int(bool(failures))


def cross(native):
    assert platform.machine() == 'x86_64'
    tests = inventory()
    dump(OUT / 'tests.json', tests)
    x86 = compile_all(HOST, X86, 'x86', tests)
    dump(OUT / 'x86.json', measure('x86', X86, x86, tests))
    arm = compile_all(HOST, ARM, 'arm', tests)
    dump(OUT / 'built.json', arm)
    if native:
        try:
            bootstrap_arm()
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
            # Transfer the cross-built cases even if the extra on-device compiler build fails.
            print('native compiler build failed:', error)


def bootstrap_arm():
    build.TARGET = ARM
    work = Path('rattle/build/compiler-arm').resolve()
    crates = build.compile_graph(HOST, 'compiler/cli/bootstrap', work, jobs=3, target=ARM)
    build.link_stage(HOST, work, crates, 'bootstrap', OUT / 'bootstrap', target=ARM)
    elf(OUT / 'bootstrap', ARM)


def arm_run():
    assert platform.machine() == 'aarch64'
    tests = json.loads((OUT / 'tests.json').read_text())
    x86 = json.loads((OUT / 'x86.json').read_text())
    built = json.loads((OUT / 'built.json').read_text())
    results = {'x86': x86, 'arm': measure('arm', ARM, built, tests)}
    dump(Path('answers.json'), results)
    elf(OUT / 'bootstrap', ARM)
    native = compile_all(OUT / 'bootstrap', ARM, 'native', tests)
    results['native'] = measure('native', ARM, native, tests)
    dump(Path('answers.json'), results)
    return compare(results)


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    OUT.mkdir(exist_ok=True)
    assert len(list(targets())) == len({name for name, *_ in targets()}) == 32
    if sys.argv[1] in ('cross', 'local'):
        cross(sys.argv[1] == 'cross')
    elif sys.argv[1] == 'arm':
        sys.exit(arm_run())
    else:
        sys.exit('expected local, cross or arm')
