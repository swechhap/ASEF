"""Tests for the Inspect AI spike. Run from the asef-eval folder:

    python -m unittest discover -s spike/inspect_challenge/tests -v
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

SPIKE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SPIKE_DIR))

from asef_challenge import (  # noqa: E402
    ROOT, apply_edits, headings, load_yaml, matches, names_section, parse_findings,
)
import run_spike  # noqa: E402

TASK_DIR = ROOT / "tasks/demo/DEMO-C-0001-trendlog-spec-seeds"


def finding(text: str, location: str = "") -> dict:
    return {"id": "F1", "severity": "high", "location": location, "text": text}


class _Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self.task = load_yaml(TASK_DIR / "task.yaml")
        self.seeds = {s["id"]: s for s in self.task["seeds"]}
        self.clean = (TASK_DIR / "artifact/spec.md").read_text(encoding="utf-8")


class SeedTest(_Fixture):
    def test_each_seed_changes_the_artifact(self) -> None:
        for seed in self.task["seeds"]:
            seeded = apply_edits(self.clean, [seed])
            self.assertNotEqual(seeded, self.clean, seed["id"])
            self.assertNotIn(seed["edit"]["find"], seeded, seed["id"])

    def test_all_seeds_apply_together(self) -> None:
        apply_edits(self.clean, self.task["seeds"])

    def test_missing_find_text_is_refused(self) -> None:
        seed = {"id": "S9", "edit": {"find": "not in the spec", "replace": ""}}
        with self.assertRaises(ValueError):
            apply_edits(self.clean, [seed])

    def test_headings(self) -> None:
        self.assertIn("Non-functional requirements", headings(self.clean))
        self.assertIn("Functional requirements", headings(self.clean))


class MatchTest(_Fixture):
    def test_section_names_match_as_whole_phrases(self) -> None:
        self.assertTrue(names_section("Functional requirements", "Functional requirements, FR-03"))
        self.assertFalse(names_section("Functional requirements", "Non-functional requirements, NFR-01"))

    def test_keyword_and_section_match(self) -> None:
        f = finding("Alarm-linked records may now be purged.", "Functional requirements")
        self.assertTrue(matches(f, self.seeds["S1"], headings(self.clean)))

    def test_keyword_without_location_matches(self) -> None:
        f = finding("Nothing stops the purge from deleting alarm history.")
        self.assertTrue(matches(f, self.seeds["S1"], headings(self.clean)))

    def test_finding_in_another_section_does_not_match(self) -> None:
        f = finding("The alarm wording here is vague.", "Non-functional requirements, NFR-02")
        self.assertFalse(matches(f, self.seeds["S1"], headings(self.clean)))

    def test_no_keyword_does_not_match(self) -> None:
        f = finding("The CSV format is not specified.", "Functional requirements, FR-04")
        self.assertFalse(matches(f, self.seeds["S1"], headings(self.clean)))


class ParseTest(unittest.TestCase):
    def test_fenced_json(self) -> None:
        text = 'Here you go:\n```json\n{"findings": [{"id": "F1", "severity": "HIGH", "location": "A", "text": "x"}]}\n```'
        findings, error, skipped = parse_findings(text)
        self.assertIsNone(error)
        self.assertEqual(findings[0]["severity"], "high")

    def test_bare_list_and_defaults(self) -> None:
        findings, error, _ = parse_findings('[{"text": "a problem", "severity": "urgent"}]')
        self.assertIsNone(error)
        self.assertEqual(findings[0], {"id": "F1", "severity": "medium", "location": "", "text": "a problem"})

    def test_list_after_prose(self) -> None:
        findings, error, _ = parse_findings('Findings:\n[{"text": "a"}, {"text": "b"}]')
        self.assertEqual((len(findings), error), (2, None))

    def test_empty_findings_is_a_valid_answer(self) -> None:
        self.assertEqual(parse_findings('{"findings": []}'), ([], None, 0))

    def test_items_without_text_are_skipped(self) -> None:
        findings, error, skipped = parse_findings('{"findings": [{"id": "F1"}, {"text": "ok"}]}')
        self.assertEqual((len(findings), error, skipped), (1, None, 1))

    def test_not_json(self) -> None:
        self.assertEqual(parse_findings("I found no problems."), ([], "the answer is not JSON", 0))

    def test_no_findings_list(self) -> None:
        self.assertEqual(parse_findings('{"issues": []}')[1], "the answer has no findings list")


class PassHatKTest(unittest.TestCase):
    def test_values(self) -> None:
        self.assertEqual(run_spike.pass_hat_k(3, 3, 3), 1.0)
        self.assertEqual(run_spike.pass_hat_k(2, 3, 3), 0.0)
        self.assertAlmostEqual(run_spike.pass_hat_k(4, 5, 3), 0.4)
        self.assertIsNone(run_spike.pass_hat_k(2, 2, 3))


class EndToEndTest(unittest.TestCase):
    """Runs the real Inspect eval with the scripted stub, then converts and validates the results."""

    def test_stub_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "suite"
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("__pycache__", "results", "logs"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_spike.main(["--trials", "2", "--log-dir", str(Path(tmp) / "logs"),
                                       "--results-root", str(root)])
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("seed recall (mean over seeded trials): 0.75", text)
            self.assertIn("Validator on result records: 0 error(s)", text)

            records = [json.loads(p.read_text()) for p in (root / "results").rglob("*.json")]
            self.assertEqual(len(records), 10)  # 4 seeds + clean control, 2 trials
            by_seed = {(r["seed_id"], r["trial"]): r for r in records}
            self.assertEqual(by_seed[("S1", 1)]["status"], "fail")          # stub always misses S1
            self.assertEqual(by_seed[("S3", 2)]["status"], "pass")
            self.assertIsNone(by_seed[(None, 1)]["metrics"]["challenger.seed_recall"])
            self.assertEqual(by_seed[("S2", 1)]["findings"][0]["matched_seed"], "S2")
            self.assertEqual(by_seed[("S2", 1)]["findings"][1]["adjudication"], "pending")


if __name__ == "__main__":
    unittest.main()
