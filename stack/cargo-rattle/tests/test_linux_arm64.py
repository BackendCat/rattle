# Copyright 2026 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0

"""`cargo rattle` on ARM64 Linux: programs are built for the machine, and `prove` stays with x86_64-linux."""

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

    def test_a_package_with_no_arm_library_is_refused_in_a_clear_sentence(self):
        with tempfile.TemporaryDirectory() as tmp, _cwd(Path(tmp)):
            code, out, err = run_cargo_rattle("new", "hello")
            self.assertEqual(code, 0, out + err)
            (Path(tmp) / "hello" / "benches").mkdir()
            (Path(tmp) / "hello" / "benches" / "one.rt").write_text("fn main() {}\n", encoding="utf-8")
            for kept, x86 in (("std/std.rti", True), ("library/empty", False)):
                package = Path(tmp) / kept.partition("/")[0]
                (package / kept).parent.mkdir(parents=True)
                for name in ("rattle", kept):
                    (package / name).write_bytes(b"")
                for command in ("build", "run", "check", "bench"):
                    with self.subTest(kept=kept, command=command), _cwd(Path(tmp) / "hello"):
                        code, out, err = run_cargo_rattle(command, "--compiler", str(package))
                        self.assertNotEqual(code, 0)
                        self.assertIn("has no standard library for ARM64 Linux", err)
                        self.assertEqual("only `prove` takes that here" in err, x86)

    def test_prove_stays_with_x86_64_linux(self):
        """It takes an x86-64 package as before, whose kit is the next thing it asks for, and no ARM64 one."""
        with tempfile.TemporaryDirectory() as tmp, _cwd(Path(tmp)):
            run_cargo_rattle("new", "hello")
            for library, says in (("std/std.rti", "this compiler package has no proof kit"),
                                  ("library/std/src/lib.rt", "`prove` is for x86_64-linux only")):
                package = Path(tmp) / library.partition("/")[0]
                (package / library).parent.mkdir(parents=True)
                for name in ("rattle", library):
                    (package / name).write_bytes(b"")
                with self.subTest(library=library), _cwd(Path(tmp) / "hello"):
                    code, out, err = run_cargo_rattle("prove", "--compiler", str(package))
                    self.assertNotEqual(code, 0)
                    self.assertIn(says, err)

    def test_doctor_rejects_a_proof_kit_beside_an_arm_compiler(self):
        with tempfile.TemporaryDirectory() as tmp:
            compiler = m.Compiler(Path(tmp) / "rattle", Path(tmp) / "library")
            self.assertEqual(m._doctor_check_prove_kit(compiler)[0], "warning")
            (Path(tmp) / "prove").mkdir()
            self.assertEqual(m._doctor_check_prove_kit(compiler)[0], "error")
