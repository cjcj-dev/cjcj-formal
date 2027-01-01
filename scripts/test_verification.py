"""Failure controls for the verification runners. Run from the repository root."""
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cbmc import run_cbmc as cbmc
from scripts import verify_all
from tla.compiler_sema_generics_coherence import run_compiler_sema_generics_coherence as coherence
from tla.spec_ch12_ch15_exc_concurrency import check_spec_exc_concurrency_smt as exc
import tlc_runner


class FinallyTyping(unittest.TestCase):
    def test_distinct_finalizers(self):
        exc.verify_theorem_2_try_typing()

    def test_finalizer_dependence_is_sat(self):
        original = exc.try_typing

        def change_acceptance(body, caught, finalizer, *args):
            ok, ty = original(body, caught, finalizer, *args)
            return exc.z3.And(ok, finalizer != exc.TY_UNIT), ty

        def change_type(body, caught, finalizer, *args):
            ok, _ = original(body, caught, finalizer, *args)
            return ok, finalizer

        for mutant in (change_acceptance, change_type):
            with self.subTest(mutant=mutant.__name__), patch.object(exc, "try_typing", mutant):
                with self.assertRaisesRegex(AssertionError, "T2_Try_FinallyTypeIndependence: .*got sat"):
                    exc.verify_theorem_2_try_typing()


class ToolResults(unittest.TestCase):
    def test_tlc_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jar = root / "tools.jar"
            jar.touch()
            for name in ("TLC_JAR", "TLA2TOOLS_JAR"):
                with patch.dict(os.environ, {"JAVA": sys.executable, name: str(jar), "PATH": ""}, clear=True):
                    self.assertEqual(tlc_runner.find_tlc()[-2:], [str(jar), "tlc2.TLC"])
            (root / "tlc").symlink_to(sys.executable)
            with patch.dict(os.environ, {"PATH": tmp}, clear=True):
                self.assertEqual(len(tlc_runner.find_tlc()), 1)

    def test_tlc_outcomes_at_both_entry_points(self):
        success = "Model checking completed. No error has been found."
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            model = root / "tla/SemaGenericsCoherence.tla"
            model.parent.mkdir()
            model.touch()
            model.with_suffix(".cfg").touch()
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(verify_all, "ROOT", root))
                stack.enter_context(patch.object(coherence, "HERE", model.parent))
                stack.enter_context(patch.object(sys, "argv", ["verify", "--cjcj", tmp, "--require-tlc"]))
                smt = stack.enter_context(patch.object(coherence, "run_smt", return_value=True))
                anchors = stack.enter_context(patch.object(coherence, "check_anchors", return_value=True))
                command = stack.enter_context(patch.object(tlc_runner, "find_tlc", return_value=["tlc"]))
                run = stack.enter_context(patch.object(subprocess, "run"))

                def check(failed):
                    self.assertEqual(coherence.main(), int(failed))
                    self.assertEqual(verify_all.run_tlc_on_new_specs(True)[0], "FAIL" if failed else "PASS")

                run.return_value = subprocess.CompletedProcess([], 0, success, "")
                check(False)
                for dependency in (smt, anchors):
                    dependency.return_value = False
                    self.assertEqual(coherence.main(), 1)
                    dependency.return_value = True
                run.return_value = subprocess.CompletedProcess([], 1, success, "")
                check(True)
                run.return_value = subprocess.CompletedProcess([], 0, "", "")
                check(True)
                run.side_effect = subprocess.TimeoutExpired("tlc", 1)
                check(True)
                command.return_value = None
                check(True)
                with patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(verify_all.run_tlc_on_new_specs(False)[0], "SKIP")
                model.with_suffix(".cfg").unlink()
                self.assertEqual(verify_all.run_tlc_on_new_specs(False)[0], "FAIL")

    def test_missing_source_and_z3_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            for flags in ([], ["-S"]):
                result = subprocess.run([sys.executable, *flags, coherence.__file__, "--cjcj", tmp],
                                        env={"PATH": ""}, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("[FAIL] anchors", result.stdout)
                if flags:
                    self.assertIn("[FAIL] Z3 SMT", result.stdout)


class MutantResults(unittest.TestCase):
    def test_native_requires_specific_assertion(self):
        spec = cbmc.HARNESSES[0]
        control = spec.controls[0]
        assertion = f"VERIFY_ASSERT FAILED at {cbmc.HARNESS_DIR / spec.source}:10: {control.message} (cond)"
        for rc, error, expected in ((-signal.SIGABRT, assertion, True), (1, "initialization error", False),
                                    (-signal.SIGABRT, "unrelated assertion", False), (0, assertion, False)):
            with patch.object(cbmc, "run_cmd", side_effect=[subprocess.CompletedProcess([], 0),
                                                            subprocess.CompletedProcess([], rc, "", error)]):
                ok, message = cbmc.run_sanitizer_check("cc", spec, [], Path.cwd(), control)
                self.assertEqual(ok, expected)
                self.assertEqual("CAUGHT" in message, expected)

    def test_cbmc_requires_complete_counterexample(self):
        control = cbmc.HARNESSES[0].controls[0]
        failure = dict(status="FAILURE", property=control.property_id, description=control.message,
                       trace=[dict(stepType="failure", property=control.property_id)])

        def result(properties, rc=10):
            output = json.dumps([{"result": properties}, {"cProverStatus": "failure"}])
            return cbmc.check_results(subprocess.CompletedProcess([], rc, output, ""), control)[0]

        self.assertTrue(result([failure]))
        self.assertFalse(result([failure], 1))
        self.assertFalse(result([dict(failure, property="other.assertion.1")]))
        self.assertFalse(result([dict(failure, trace=[])]))
        self.assertFalse(result([failure, dict(failure, property="main.unwind.1")]))
        self.assertFalse(result([failure, dict(failure, status="UNKNOWN")]))
        error = subprocess.CompletedProcess([], 10, "VERIFICATION FAILED", "initialization error")
        self.assertFalse(cbmc.check_results(error, control)[0])


if __name__ == "__main__":
    unittest.main()
