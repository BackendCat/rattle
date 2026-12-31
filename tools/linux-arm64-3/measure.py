# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Builds and runs each program of rattle/tests/programs/linux as its BUILD.bazel says, for x86-64 and ARM64 Linux.

`cross`, on x86-64, builds for both and runs the x86-64 programs. `arm`, on ARM64, runs the programs that came from
there, builds all of them again, runs those too, and compares. Run it from the root of the repository.

A program that names x86_64-linux as its only target can't be built for ARM64. It stays in the list as not built, and
a copy without that line, `NAME, no targets line`, is measured beside it on both machines.
"""
import json
import os
import platform
import resource
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, 'rattle/bootstrap/macos')
import build_rattle as build
import generate_sources as graph

X86, ARM = 'x86_64-linux', 'aarch64-linux'
MACHINE = {X86: 62, ARM: 183}
PROGRAMS = Path('rattle/tests/programs').resolve()
OUT = Path('programs').resolve()
WORK = Path('rattle/build').resolve()
HOST = WORK / 'stage1/bootstrap'
STD = graph.all_crates('library/std')
TARGETS_LINE = '#![targets("x86_64-linux")]\n'
COPY = ', no targets line'
RUNS = 3


def cases():
    """{name: (source, what program_test was given)}, from the BUILD files, which are also Python."""
    found = {}
    for file in sorted(PROGRAMS.rglob('BUILD.bazel')):
        if 'linux' not in str(file.relative_to(PROGRAMS)):
            continue
        tests = []
        exec(file.read_text(), {'load': lambda *names: None, 'program_test': lambda **test: tests.append(test)})
        [test] = tests
        assert test['deps'] == ['//library/std'], file
        source = file.parent / 'src/main.rt'
        test['expected'] = (file.parent / test['output']).read_text() if 'output' in test else ''
        found[test['name']] = source, test
        text = source.read_text()
        if TARGETS_LINE in text:
            copy = WORK / 'copies' / test['name'] / 'src/main.rt'
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(text.replace(TARGETS_LINE, ''))
            found[test['name'] + COPY] = copy, test
    return found


def command(*words):
    print(shlex.join(map(str, words)))
    done = subprocess.run(words, capture_output=True, timeout=300)
    if done.returncode:
        raise RuntimeError(f'{done.returncode}: {(done.stdout + done.stderr).decode(errors="replace")}')


def check_elf(program, target):
    head = program.read_bytes()[:20]
    assert head[:5] == b'\x7fELF\x02' and int.from_bytes(head[18:20], 'little') == MACHINE[target], program
    program.chmod(0o755)


def build_all(compiler, target, label):
    """The rows of a build: {name: {'built': True}} or the compiler's message."""
    arm, work, programs = target == ARM, WORK / label, OUT / label
    work.mkdir(parents=True, exist_ok=True)
    programs.mkdir(exist_ok=True)
    step, flags = ('mir', []) if arm else ('object', ['--baseline'])
    common = ['--target', target] if arm else []
    library = ['--library-crates', build.LIBRARY_CRATES]

    def compile_crate(name, source, deps):
        below = [word for dep in deps for word in ('--interface', work / f'{dep}.interface',
                                                   '--codegen-interface', work / f'{dep}.rtc')]
        return [*library, '--crate-name', name, *below], [compiler, step, *common, *flags], work / f'{name}.{step}'

    for crate in STD:
        name, source = build.crate_name(crate), graph.crate_root(crate)
        words, compile_step, output = compile_crate(name, source, [build.crate_name(dep) for dep in graph.deps_of(crate)])
        command(compiler, 'interface', '--target', target, *words, '--output', work / f'{name}.interface',
                '--codegen-output', work / f'{name}.rtc', source)
        command(*compile_step, *words, '--output', output, source)

    rows = {}
    for name, (source, test) in cases().items():
        crate, program = test['name'], programs / name
        words, compile_step, output = compile_crate(crate, source, ['core', 'std'])
        try:
            command(*compile_step, *words, '--output', output, source)
            command(compiler, 'arm64-link' if arm else 'link', '--unproved', *common, *library, '--crate-name', crate,
                    '--output', program, *(work / f'{build.crate_name(it)}.{step}' for it in STD), output)
            check_elf(program, target)
            rows[name] = {'built': True}
        except RuntimeError as error:
            print(f'{name}: {error}')
            rows[name] = {'built': False, 'message': str(error)}
    return rows


def set_limits():
    resource.setrlimit(resource.RLIMIT_STACK, (8192 * 1024, 8192 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run(words, test, trace=None):
    """As tests/defs.bzl runs it: a scratch folder as the argument, no input, the output in a file. The program leads
    no process group. A negative status is the signal that ended it."""
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        for name in ('argument', 'here'):
            (folder / name).mkdir()
        with open(folder / 'out', 'wb') as out, open(folder / 'err', 'wb') as err:
            child = subprocess.Popen([*words, folder / 'argument'], cwd=folder / 'here', stdin=subprocess.DEVNULL,
                                     stdout=out, stderr=err, env={'PATH': '/usr/bin:/bin'}, preexec_fn=set_limits)
            try:
                if 'signal' in test:
                    end = time.monotonic() + 20
                    while not (folder / 'out').stat().st_size and child.poll() is None and time.monotonic() < end:
                        time.sleep(0.01)
                    child.send_signal(getattr(signal, 'SIG' + test['signal']))
                status = child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                status = 'timeout'
        return {'status': status, 'stdout': (folder / 'out').read_text(errors='backslashreplace'),
                'stderr': (folder / 'err').read_text(errors='backslashreplace')}


def run_all(label, target, rows):
    for name, (_, test) in cases().items():
        row = rows[name]
        if not row['built']:
            continue
        program = OUT / label / name
        check_elf(program, target)
        answers = [run([program], test) for _ in range(RUNS)]
        row.update(answers[0], steady=all(it == answers[0] for it in answers))
        row['as_expected'] = row['status'] == test.get('status', 0) and row['stdout'] == test['expected']
        if not row['steady']:
            row['answers'] = answers
        if shutil.which('strace') and 'signal' not in test:
            calls = OUT / f'{label}-{name}.strace'
            run(['strace', '-f', '-o', calls, program], test)
        print(label, name, row['status'], 'as expected' if row['as_expected'] else 'NOT AS EXPECTED')
    return rows


def write(path, answers):
    path.write_text(json.dumps(answers, indent=2) + '\n')


def cross():
    assert platform.machine() == 'x86_64'
    write(OUT / 'x86.json', {'kernel': platform.release(), 'rows': run_all('x86', X86, build_all(HOST, X86, 'x86'))})
    write(OUT / 'built.json', build_all(HOST, ARM, 'arm'))
    build.TARGET = ARM
    crates = build.compile_graph(HOST, 'compiler/cli/bootstrap', WORK / 'compiler-arm', jobs=3, target=ARM)
    build.link_stage(HOST, WORK / 'compiler-arm', crates, 'bootstrap', OUT / 'bootstrap', target=ARM)


def arm():
    assert platform.machine() == 'aarch64'
    x86 = json.loads((OUT / 'x86.json').read_text())
    answers = {'kernels': {'x86': x86['kernel'], 'arm': platform.release()}, 'x86': x86['rows']}
    answers['arm'] = run_all('arm', ARM, json.loads((OUT / 'built.json').read_text()))
    write(Path('answers.json'), answers)
    check_elf(OUT / 'bootstrap', ARM)
    answers['native'] = run_all('native', ARM, build_all(OUT / 'bootstrap', ARM, 'native'))
    write(Path('answers.json'), answers)
    print(answers['kernels'])
    for name, x86_row in answers['x86'].items():
        rows = [x86_row, answers['arm'][name], answers['native'][name]]
        if not all(row['built'] for row in rows):
            verdict = 'NOT BUILT'
        elif not all(row['steady'] and all(row[key] == x86_row[key] for key in ('status', 'stdout', 'stderr')) for row in rows):
            verdict = 'DIFFERENT'
        else:
            verdict = 'same'
        print(f'{name}: {verdict}, status', *(row.get('status', '-') for row in rows))


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    assert len([name for name in cases() if not name.endswith(COPY)]) == 8
    {'cross': cross, 'arm': arm}[sys.argv[1]]()
