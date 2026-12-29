# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Additional checks from stack/http. Replay the seed inputs without a random search."""
import codecs
import json
import re
import subprocess
import sys
from pathlib import Path

from measure import ARM, OUT, X86, command, dump, elf, inventory

rust = OUT / 'rust'
fuzz = Path('stack/http/fuzz')
driver = rust / 'driver.rs'
driver.write_text("""
fn main() {
    let data = std::fs::read(std::env::args().nth(1).unwrap()).unwrap();
    assert_eq!(corpus::LLVMFuzzerTestOneInput(data.as_ptr(), data.len()), 0);
}
""")
rows = {}


def check(name, *cmd):
    p = subprocess.run(cmd, capture_output=True, timeout=20)
    rows[name] = dict(stdout=p.stdout.hex(), stderr=p.stderr.hex(), status=p.returncode)
    print(name, p.returncode)


tests = inventory()
for crate, cases in tests.items():
    exe = rust / (crate + '-tests')
    elf(exe, ARM if sys.argv[1] == 'arm' else X86)
    for path in cases:
        check(path, exe, '--exact', path.split('::', 1)[1], '-q')

for script in ['specs.py', 'heads.py']:
    check(script, sys.executable, '-B', 'stack/http/' + script)
for name in ['request', 'chunked']:
    binfile = rust / name
    command(['rustc', '--edition', '2024', '--crate-type', 'rlib', '--crate-name', 'corpus',
             '--extern', f'http={rust}/libhttp.rlib', fuzz / (name + '.rs'), '-o', rust / 'libcorpus.rlib'])
    command(['rustc', '--edition', '2024', '-L', rust, '--extern', f'corpus={rust}/libcorpus.rlib',
             driver, '-o', binfile])
    elf(binfile, ARM if sys.argv[1] == 'arm' else X86)
    block = (fuzz / 'run.sh').read_text().split('\n' + name + ')')[1].split(';;')[0]
    pattern = r"printf '([^']+)' > \"\$out/seeds/(\w+)\""
    for data, seed in re.findall(pattern, block):
        path = rust / (name + '-' + seed)
        path.write_bytes(codecs.escape_decode(data.encode())[0])
        check(name + '/' + seed, binfile, path)
assert len(rows) == 205


def checked(results):
    # libtest alone prints elapsed wall time. Check it is a duration and compare all other bytes.
    outputs = {}
    for name, row in results.items():
        assert row['status'] == 0 and row['stderr'] == '', (name, row)
        out = bytes.fromhex(row['stdout'])
        if '::' in name:
            assert b'1 passed; 0 failed; 0 ignored;' in out, (name, row)
            out, count = re.subn(rb'finished in [0-9]+\.[0-9]+s\n', b'finished in <seconds>\n', out)
            assert count == 1, (name, row)
        else:
            assert out == b'', (name, row)
        outputs[name] = out
    return outputs


if sys.argv[1] == 'arm':
    dump(Path('extras-arm.json'), rows)
    assert checked(rows) == checked(json.loads((OUT / 'extras.json').read_text()))
    assert tests == json.loads((OUT / 'tests.json').read_text())
else:
    dump(OUT / 'extras.json', rows)
    checked(rows)
