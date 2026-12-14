"""Tests for tools/validate.py. Run from the asef-eval folder:

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import validate  # noqa: E402

CHALLENGE = "tasks/demo/DEMO-C-0001-trendlog-spec-seeds/task.yaml"
DELIVERY = "tasks/demo/DEMO-D-0001-trendlog-retention/task.yaml"


class SuiteCopy(unittest.TestCase):
    """Each test edits its own copy of the suite."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "asef-eval"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns("__pycache__", "results"))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def load(self, rel: str) -> dict:
        return yaml.safe_load((self.root / rel).read_text(encoding="utf-8"))

    def save(self, rel: str, data: dict) -> None:
        (self.root / rel).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def errors(self) -> list[str]:
        return validate.validate(self.root).errors

    def assertError(self, fragment: str) -> None:
        errs = self.errors()
        self.assertTrue(any(fragment in e for e in errs), f"no error containing {fragment!r}; got {errs}")


class ShippedSuiteTest(unittest.TestCase):
    def test_shipped_suite_has_no_errors(self) -> None:
        report = validate.validate(ROOT)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.counts["tasks"], 3)
        self.assertEqual(report.counts["configs"], 3)
        self.assertEqual(report.counts["comparisons"], 2)

    def test_drafts_warn_about_placeholders(self) -> None:
        report = validate.validate(ROOT)
        self.assertTrue(any("DEMO-D-0001" in w and "placeholder" in w for w in report.warnings))

    def test_strict_mode_fails_on_warnings(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(validate.main([str(ROOT)]), 0)
            self.assertEqual(validate.main([str(ROOT), "--strict"]), 1)
        self.assertIn("0 error(s)", out.getvalue())


class TaskChecksTest(SuiteCopy):
    def test_unknown_metric(self) -> None:
        task = self.load(CHALLENGE)
        task["metrics"].append("challenger.made_up")
        self.save(CHALLENGE, task)
        self.assertError("unknown metric challenger.made_up")

    def test_metric_for_another_kind(self) -> None:
        task = self.load(CHALLENGE)
        task["metrics"].append("outcome.hidden_tests")
        self.save(CHALLENGE, task)
        self.assertError("does not apply to challenge tasks")

    def test_seed_text_must_occur_once(self) -> None:
        task = self.load(CHALLENGE)
        task["seeds"][1]["edit"]["find"] = "text that is not in the spec"
        self.save(CHALLENGE, task)
        self.assertError("seed S2: edit.find occurs 0 times")

    def test_id_letter_must_match_kind(self) -> None:
        task = self.load(CHALLENGE)
        task["kind"] = "verdict"
        task.pop("artifact"), task.pop("seeds"), task.pop("seed_mode"), task.pop("clean_control")
        task.update(evidence={"pr": "x", "ci_artifacts_dir": "artifact"},
                    label={"verdict": "verified", "labelled_by": "x", "rationale": "x"}, tamper_seeds=[])
        self.save(CHALLENGE, task)
        self.assertError("should use the letter V")

    def test_block_from_another_kind(self) -> None:
        task = self.load(CHALLENGE)
        task["label"] = {"verdict": "verified", "labelled_by": "x", "rationale": "x"}
        self.save(CHALLENGE, task)
        self.assertError("label belongs to another task kind")

    def test_ready_task_with_placeholder(self) -> None:
        task = self.load(DELIVERY)
        task["status"] = "ready"
        self.save(DELIVERY, task)
        self.assertError("ready task still has placeholders")

    def test_ready_task_with_missing_hidden_test(self) -> None:
        task = self.load(DELIVERY)
        task["status"] = "ready"
        self.save(DELIVERY, task)
        self.assertError("hidden/tests/test_retention_purge.py not found")

    def test_hidden_file_outside_hidden_folder(self) -> None:
        task = self.load(DELIVERY)
        task["hidden"]["reference_requirements_file"] = "request.md"
        self.save(DELIVERY, task)
        self.assertError("request.md must be under hidden/")

    def test_agent_input_inside_hidden_folder(self) -> None:
        task = self.load(DELIVERY)
        task["input"]["clarifications_file"] = "hidden/reference-requirements.md"
        self.save(DELIVERY, task)
        self.assertError("must not be under hidden/")

    def test_path_escaping_task_folder(self) -> None:
        task = self.load(DELIVERY)
        task["input"]["request_file"] = "../../../scoring/scoring.yaml"
        self.save(DELIVERY, task)
        self.assertError("escapes the task folder")

    def test_duplicate_task_id(self) -> None:
        src = self.root / "tasks/demo/DEMO-C-0001-trendlog-spec-seeds"
        shutil.copytree(src, self.root / "tasks/demo/DEMO-C-0001-copy")
        self.assertError("task id DEMO-C-0001 is used twice")

    def test_schema_violation_is_reported(self) -> None:
        task = self.load(CHALLENGE)
        task["split"] = "training"
        self.save(CHALLENGE, task)
        self.assertError("split: 'training' is not one of")


class ConfigAndComparisonTest(SuiteCopy):
    def test_challenger_must_use_different_family(self) -> None:
        cfg = self.load("configs/asef-bundle.yaml")
        cfg["roles"]["challenger"]["family"] = cfg["roles"]["default"]["family"]
        self.save("configs/asef-bundle.yaml", cfg)
        self.assertError("must use a different model family")

    def test_enabled_challenger_needs_role(self) -> None:
        cfg = self.load("configs/asef-bundle.yaml")
        del cfg["roles"]["challenger"]
        self.save("configs/asef-bundle.yaml", cfg)
        self.assertError("no challenger role")

    def test_comparison_with_unknown_config(self) -> None:
        cmp_ = self.load("comparisons/stock-vs-bundle.yaml")
        cmp_["candidate"] = "missing-config"
        self.save("comparisons/stock-vs-bundle.yaml", cmp_)
        self.assertError("candidate config missing-config not found")

    def test_challenge_comparison_needs_challenger_on_both_sides(self) -> None:
        cmp_ = self.load("comparisons/challenger-on-vs-off.yaml")
        cmp_["tasks"]["kinds"] = ["challenge"]
        cmp_["primary_metric"] = "challenger.seed_recall"
        cmp_["guard_metrics"] = []
        cmp_["report_metrics"] = []
        self.save("comparisons/challenger-on-vs-off.yaml", cmp_)
        self.assertError("need the Challenger enabled in baseline")

    def test_gate_with_unknown_metric(self) -> None:
        scoring = self.load("scoring/scoring.yaml")
        scoring["gates"]["release"]["require"].append({"metric": "outcome.nope", "rule": "min", "value": 1})
        self.save("scoring/scoring.yaml", scoring)
        self.assertError("gate release uses unknown metric outcome.nope")


class ResultChecksTest(SuiteCopy):
    def _result(self) -> tuple[Path, dict]:
        path = self.root / "examples/result.example.json"
        return path, json.loads(path.read_text(encoding="utf-8"))

    def test_result_with_metric_for_another_kind(self) -> None:
        path, data = self._result()
        data["metrics"]["outcome.build"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertError("metric outcome.build does not apply to challenge tasks")

    def test_result_with_unknown_seed(self) -> None:
        path, data = self._result()
        data["findings"][0]["matched_seed"] = "S9"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertError("matches unknown seed S9")

    def test_error_status_needs_error_block(self) -> None:
        path, data = self._result()
        data["status"] = "error_infra"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertError("status error_infra needs an error block")


if __name__ == "__main__":
    unittest.main()
