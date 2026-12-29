# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0

"""An ARM64 Linux developer points cargo-rattle at a locally built compiler."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_cargo_rattle import _cwd, cargo_rattle as m, run_cargo_rattle


@mock.patch.dict(os.environ, RATTLE_STD="")
@mock.patch.multiple(m, IS_WINDOWS=False, IS_MAC=False)
@mock.patch.object(m, "LINUX_MACHINE", "aarch64", create=True)
class LinuxArm64Tests(unittest.TestCase):
    def test_host_selects_a_linux_package_of_its_own(self):
        for machine in ("aarch64", "arm64", "x86_64"):
            with self.subTest(machine=machine), mock.patch.object(m, "LINUX_MACHINE", machine):
                target = "x86_64-linux" if machine == "x86_64" else "aarch64-linux"
                self.assertEqual(m.compiler_names(), ("rattle", "rattle-" + target, target))

    def test_build_reads_the_sources_and_rebuilds_after_a_library_edit(self):
        commands = []

        def compile_program(job, command, *args, **kwargs):
            commands.append(command)
            Path(command[command.index("--output") + 1]).write_bytes(b"program")
            return 0, "", ""

        with tempfile.TemporaryDirectory() as tmp, _cwd(Path(tmp)):
            package = Path(tmp) / "compiler"
            package.mkdir()
            (package / "rattle").write_bytes(b"")
            for name in ("core", "os", "access", "global", "alloc", "heap", "std"):
                src = package / "library" / name / "src"
                src.mkdir(parents=True)
                (src / "lib.rt").write_text("", encoding="utf-8")
            module = src / "env.rt"
            module.write_text("pub const K: u8 = 1;", encoding="utf-8")
            code, out, err = run_cargo_rattle("new", "hello")
            self.assertEqual(code, 0, out + err)
            with _cwd(Path(tmp) / "hello"), mock.patch.object(m.Build, "run", compile_program):
                for n in (1, 1, 2):
                    if n == 2:
                        module.write_text("pub const K: u8 = 2;", encoding="utf-8")
                    code, out, err = run_cargo_rattle("build", "--compiler", str(package))
                    self.assertEqual(code, 0, out + err)
            self.assertEqual(len(commands), 2)
            for command in commands:
                self.assertEqual(command[1:3], ["build", "--unproved"])
                self.assertEqual(command[command.index("--target") + 1], "aarch64-linux")
                self.assertNotIn("--baseline", command)
                self.assertEqual(len([v for v in command if "/src/lib.rt" in v.replace('\\', "/")]), 7)
                self.assertFalse(any(v.endswith(".rti") for v in command))
            self.assertIn("nothing was proved", out + err)

    def test_prove_cannot_use_an_x86_proof_kit(self):
        code, out, err = run_cargo_rattle("prove")
        self.assertNotEqual(code, 0)
        self.assertIn("ARM64 Linux", out + err)

    def test_doctor_rejects_a_proof_kit_beside_an_arm_compiler(self):
        with tempfile.TemporaryDirectory() as tmp:
            compiler = m.Compiler(Path(tmp) / "rattle", Path(tmp) / "library")
            self.assertEqual(m._doctor_check_prove_kit(compiler)[0], "warning")
            (Path(tmp) / "prove").mkdir()
            self.assertEqual(m._doctor_check_prove_kit(compiler)[0], "error")
