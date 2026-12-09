"""2026-12-06 (user): an optional log(x+1) -- or log2(x+1) -- after SNAIL, RLE, TMM, quantile or FPKM."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.data.normalization import (  # noqa: E402
    apply_log_transform,
    normalization_input_report,
    normalization_record_path,
)
from netzoo_agent_core.lean.request_facts import non_count_scale  # noqa: E402
from netzoo_agent_core.normalization_request import log_transform_named  # noqa: E402
from decision_fixtures import normalization_decision  # noqa: E402
from workflow_registry import executor_arguments  # noqa: E402

RSCRIPT = os.environ.get("NETZOO_RSCRIPT", "/opt/conda/envs/netzoo-r/bin/Rscript")
HAS_R_ENV = Path(RSCRIPT).is_file()
try:
    import importlib.util

    HAS_PYSNAIL = importlib.util.find_spec("pysnail") is not None
except (ImportError, ValueError):
    HAS_PYSNAIL = False


def _counts(genes: int = 120, samples: int = 6, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    mean = rng.lognormal(3, 1.5, size=genes)
    depth = rng.uniform(0.5, 2.0, size=samples)
    return pd.DataFrame(rng.poisson(mean[:, None] * depth[None, :]),
                        index=[f"G{i}" for i in range(genes)], columns=[f"S{j}" for j in range(samples)])


class ApplyLogTransformTests(unittest.TestCase):
    def _written(self, frame: pd.DataFrame, tmp: str) -> Path:
        path = Path(tmp) / "norm.tsv"
        frame.to_csv(path, sep="\t", index_label="gene")
        return path

    def test_natural_log_of_x_plus_one(self):
        frame = pd.DataFrame({"S1": [0.0, 1.5, 99.0], "S2": [3.0, 0.0, 1e6]}, index=["A", "B", "C"])
        with tempfile.TemporaryDirectory() as tmp:
            path = self._written(frame, tmp)
            self.assertEqual(apply_log_transform(path, "log1p"), "ln(x+1) (natural log)")
            logged = pd.read_csv(path, sep="\t", index_col=0)
        self.assertEqual(list(logged.index), ["A", "B", "C"])
        self.assertEqual(logged.index.name, "gene")
        self.assertTrue(np.allclose(logged.to_numpy(), np.log(frame.to_numpy() + 1)))
        self.assertEqual(float(logged.loc["A", "S1"]), 0.0)  # a zero stays zero

    def test_log2(self):
        frame = pd.DataFrame({"S1": [0.0, 1.0, 3.0]}, index=["A", "B", "C"])
        with tempfile.TemporaryDirectory() as tmp:
            path = self._written(frame, tmp)
            apply_log_transform(path, "log2p1")
            logged = pd.read_csv(path, sep="\t", index_col=0)
        self.assertEqual(list(logged["S1"]), [0.0, 1.0, 2.0])

    def test_refuses_negative_values_and_unknown_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._written(pd.DataFrame({"S1": [-2.0, 1.0]}, index=["A", "B"]), tmp)
            with self.assertRaisesRegex(ValueError, "negative"):
                apply_log_transform(path, "log1p")
            with self.assertRaisesRegex(ValueError, "log transform must be one of"):
                apply_log_transform(path, "log10")


class RequestWordsTests(unittest.TestCase):
    def test_read_from_the_request(self):
        cases = {
            "Normalize data/x.tsv with TMM, then log(x+1).": "log2p1",
            "Normalize my raw counts with SNAIL and apply log2(x+1) afterwards.": "log2p1",
            "Run RLE on data/c.tsv then log-transform the result": "log2p1",
            "Normalize with quantile, then take the log2": "log2p1",
            "Normalize with FPKM using lengths data/l.tsv, then log1p": "log1p",
            "請用 TMM 正規化 data/x.tsv，之後取 log(x+1)": "log2p1",
            "Normalize with TMM, then ln(x+1)": "log1p",
            "Normalize with TMM, then take the natural log": "log1p",
            "請用 SNAIL 正規化，然後做 log2 轉換": "log2p1",
            "Normalize with SNAIL log_transform=log2p1": "log2p1",
        }
        for task, expected in cases.items():
            with self.subTest(task=task):
                self.assertEqual(log_transform_named(task), expected)

    def test_not_asked(self):
        for task in (
            "Normalize data/x.tsv with SNAIL",
            "Normalize with SNAIL, no log transform",
            "Normalize with TMM, then log10(x+1)",  # a base this step does not take: not silently changed to ln
            "My data are log-transformed values; normalize with TMM",  # the input's scale, not a request
            "My matrix is log2(TPM+1); normalize it with TMM",
        ):
            with self.subTest(task=task):
                self.assertIsNone(log_transform_named(task))

    def test_log_request_is_not_read_as_the_input_scale(self):
        for task in ("Normalize data/x.tsv with TMM, then log(x+1).", "Run RLE on data/c.tsv then log-transform it",
                     "Normalize with quantile, then take the log2"):
            with self.subTest(task=task):
                self.assertEqual(non_count_scale(task), "")

    def test_decision_carries_it(self):
        decision = normalization_decision("Normalize /data/counts.tsv with TMM, then log2(x+1), save to /data/t.tsv.")
        self.assertEqual((decision.normalization_method, decision.log_transform), ("tmm", "log2p1"))
        self.assertEqual(executor_arguments("normalize_expression", decision)["log_transform"], "log2p1")
        plain = normalization_decision("Normalize /data/counts.tsv with TMM and save it to /data/t.tsv.")
        self.assertIsNone(plain.log_transform)
        self.assertNotIn("log_transform", plain.model_dump())  # unset fields leave decision dumps unchanged

    def test_setting_words_are_typed(self):
        base = dict(action="normalize_expression", in_scope=True, should_execute=True, confidence=1.0, reason="t")
        for words, expected in (("log(x+1)", "log2p1"), ("log2(x+1)", "log2p1"), ("ln(x+1)", "log1p"), ("yes", "log2p1"),
                                ("none", None), (True, "log2p1"), ("", None)):
            with self.subTest(words=words):
                self.assertEqual(TaskDecision(**base, log_transform=words).log_transform, expected)
        with self.assertRaises(ValueError):
            TaskDecision(**base, log_transform="log10(x+1)")


class InputReportTests(unittest.TestCase):
    def test_report_states_the_log_step_and_refuses_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            expression = Path(tmp) / "counts.tsv"
            _counts().to_csv(expression, sep="\t")
            report, ok, _ = normalization_input_report(str(expression), str(Path(tmp) / "o.tsv"), "", "median", "tmm",
                                                       "", "log1p")
            self.assertTrue(ok, report)
            self.assertIn("- then: ln(x+1) (natural log) of the normalized values", report)
            report, ok, _ = normalization_input_report(str(expression), str(Path(tmp) / "o.tsv"), "", "median", "tmm",
                                                       "", "log10")
            self.assertFalse(ok)


def _run(script: str, args: list[str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(SCRIPTS_DIR), os.environ.get("PYTHONPATH", "")])}
    return subprocess.run([sys.executable, str(SCRIPTS_DIR / script), *args], capture_output=True, text=True, env=env,
                          timeout=300)


@unittest.skipUnless(HAS_R_ENV, "the R environment exists only in the Docker runtime")
class RRunnerLogTests(unittest.TestCase):
    def test_each_r_method_then_log(self):
        counts = _counts()
        lengths = np.random.default_rng(2).integers(300, 9000, size=len(counts))
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            expression = tmp / "counts.tsv"
            counts.to_csv(expression, sep="\t")
            table = tmp / "lengths.tsv"
            pd.Series(lengths, index=counts.index).rename("length").to_csv(table, sep="\t", index_label="gene")
            for method in ("rle", "tmm", "quantile", "fpkm"):
                with self.subTest(method=method):
                    extra = ["-l", str(table)] if method == "fpkm" else []
                    plain, logged = tmp / f"{method}.tsv", tmp / f"{method}-log.tsv"
                    self.assertEqual(_run("run_r_normalization.py", ["-m", method, "-e", str(expression), "-o",
                                                                     str(plain), *extra]).returncode, 0)
                    result = _run("run_r_normalization.py", ["-m", method, "-e", str(expression), "-o", str(logged),
                                                             *extra, "--log-transform", "log1p"])
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Then ln(x+1)", result.stdout)
                    expected = np.log1p(pd.read_csv(plain, sep="\t", index_col=0).to_numpy())
                    self.assertTrue(np.allclose(pd.read_csv(logged, sep="\t", index_col=0).to_numpy(), expected,
                                                rtol=1e-8))
                    record = json.loads(normalization_record_path(logged).read_text())
                    self.assertEqual(record["log_transform"], "log1p")
                    self.assertTrue(record["scale"].endswith("then ln(x+1) (natural log)"))
                    self.assertIsNone(json.loads(normalization_record_path(plain).read_text())["log_transform"])


@unittest.skipUnless(HAS_PYSNAIL, "PySNAIL is installed only in the Docker runtime")
class SnailRunnerLogTests(unittest.TestCase):
    def test_snail_then_log2(self):
        counts = _counts(genes=200, samples=8)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            expression = tmp / "counts.tsv"
            counts.to_csv(expression, sep="\t")
            plain, logged = tmp / "snail.tsv", tmp / "snail-log.tsv"
            self.assertEqual(_run("run_pysnail.py", ["-e", str(expression), "-o", str(plain)]).returncode, 0)
            result = _run("run_pysnail.py", ["-e", str(expression), "-o", str(logged), "--log-transform", "log2p1"])
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = np.log2(pd.read_csv(plain, sep="\t", index_col=0).to_numpy() + 1)
            self.assertTrue(np.allclose(pd.read_csv(logged, sep="\t", index_col=0).to_numpy(), expected, rtol=1e-8))
            record = json.loads(normalization_record_path(logged).read_text())
            self.assertEqual((record["log_transform"], record["scale"]), ("log2p1", "count scale, then log2(x+1)"))


if __name__ == "__main__":
    unittest.main()


class LeanPathTests(unittest.TestCase):
    """The lean decider's plan: the request's words set it, and the model's own setting reading agrees with it."""

    def test_lean_plan_carries_log_transform(self):
        from test_lean_graph import form, run

        with tempfile.TemporaryDirectory() as tmp:
            counts = Path(tmp) / "counts.tsv"
            _counts().to_csv(counts, sep="\t")
            task = f"Normalize {counts} with TMM, then log2(x+1)."
            setting = {"setting": "NORMALIZE-EXPRESSION.log_transform", "value": "log2(x+1)", "quote": "log2(x+1)"}
            for settings in ([], [setting]):
                with self.subTest(settings=settings):
                    result, _ = run(task, form(steps=["NORMALIZE-EXPRESSION"], settings=settings))
                    decision = TaskDecision.model_validate(result["decision"])
                    self.assertEqual((decision.normalization_method, decision.log_transform), ("tmm", "log2p1"))
                    notes = json.dumps(result, default=str)
                    self.assertNotIn("could not be set", notes)

    def test_decider_is_told_the_control(self):
        from netzoo_agent_core.lean import tools_text

        line = next(line for line in tools_text().split("\n") if line.startswith("- NORMALIZE-EXPRESSION"))
        self.assertIn("log_transform none (default), log2p1 = log2(x+1) (a plain log(x+1)) or log1p = natural log(x+1)", line)
