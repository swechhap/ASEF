#!/usr/bin/env python3
"""Validate the ASEF eval suite: scoring config, configurations, comparisons, tasks and result records.

Usage:
    python tools/validate.py [ROOT] [--strict]

ROOT defaults to the folder above tools/. Exit code is 0 when there are no errors
(and, with --strict, no warnings), 1 otherwise.

Besides the JSON schemas in schema/, it checks what a schema cannot:
  - metric ids a task, comparison, gate or result uses exist and apply to that task kind
  - task ids are unique, match their kind and their folder name
  - hidden files live under the task's hidden/ folder; no path escapes the task folder
  - each challenge seed's text occurs exactly once in the clean artifact
  - the Challenger role uses a different model family from the default role
  - ready tasks have every referenced file and no <placeholders>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml
from jsonschema import Draft202012Validator

SCHEMA_VERSION = "0.1"
PLACEHOLDER = re.compile(r"<[A-Za-z0-9][A-Za-z0-9 _./-]*>")
KIND_LETTER = {"delivery": "D", "challenge": "C", "verdict": "V"}
KIND_CATEGORIES = {
    "delivery": {"incident-fix", "coml-change", "protobuf-compat", "cross-layer-feature", "refactor"},
    "challenge": {"spec-review", "design-review", "code-review", "test-review"},
    "verdict": {"proof-verdict"},
}
KIND_BLOCKS = {
    "delivery": {"input", "hidden"},
    "challenge": {"artifact", "seeds", "seed_mode", "clean_control"},
    "verdict": {"evidence", "label", "tamper_seeds"},
}
ALL_BLOCKS = set().union(*KIND_BLOCKS.values())
SCHEMA_NAMES = ("task", "config", "comparison", "scoring", "result")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    def error(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"{where}: {msg}")


def _load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _placeholders(value: Any) -> list[str]:
    if isinstance(value, str):
        return PLACEHOLDER.findall(value)
    if isinstance(value, dict):
        return [p for v in value.values() for p in _placeholders(v)]
    if isinstance(value, list):
        return [p for v in value for p in _placeholders(v)]
    return []


def _schema_ok(report: Report, where: str, data: Any, validator: Draft202012Validator) -> bool:
    errors = sorted(validator.iter_errors(data), key=lambda e: [str(p) for p in e.absolute_path])
    for err in errors:
        loc = "/".join(str(p) for p in err.absolute_path) or "(root)"
        report.error(where, f"{loc}: {err.message}")
    return not errors


def _is_within(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def _inside(base: Path, rel: str) -> Path | None:
    """Resolve rel against base; None when it escapes base."""
    target = (base / rel).resolve()
    return target if _is_within(target, base) else None


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def load_schemas(root: Path, report: Report) -> dict[str, Draft202012Validator]:
    validators: dict[str, Draft202012Validator] = {}
    for name in SCHEMA_NAMES:
        path = root / "schema" / f"{name}.schema.json"
        if not path.is_file():
            report.error(_rel(root, path), "schema file is missing")
            continue
        schema = _load_json(path)
        Draft202012Validator.check_schema(schema)
        validators[name] = Draft202012Validator(schema)
    return validators


def check_scoring(root: Path, schemas: dict, report: Report) -> dict[str, dict]:
    path = root / "scoring" / "scoring.yaml"
    where = _rel(root, path)
    if not path.is_file():
        report.error(where, "scoring config is missing")
        return {}
    data = _load_yaml(path)
    if not _schema_ok(report, where, data, schemas["scoring"]):
        return {}

    metrics: dict[str, dict] = {}
    for metric in data["metrics"]:
        mid = metric["id"]
        if mid in metrics:
            report.error(where, f"metric {mid} is defined twice")
        metrics[mid] = metric
        if metric["critical"] and "pass_when" not in metric:
            report.error(where, f"critical metric {mid} needs pass_when")
        if metric["type"] == "judge":
            if "judge" not in metric:
                report.error(where, f"judge metric {mid} needs a judge block")
            elif not (root / metric["judge"]["rubric"]).is_file():
                report.error(where, f"metric {mid}: rubric {metric['judge']['rubric']} not found")
        elif "judge" in metric:
            report.error(where, f"metric {mid} is not type judge but has a judge block")
        if "pass_when" in metric:
            value = metric["pass_when"]["value"]
            if (metric["unit"] == "boolean") != isinstance(value, bool):
                report.error(where, f"metric {mid}: pass_when value does not suit unit {metric['unit']}")

    for name, gate in data["gates"].items():
        for req in gate["require"]:
            if req["metric"] not in metrics:
                report.error(where, f"gate {name} uses unknown metric {req['metric']}")
            if req["rule"] in ("min", "max") and "value" not in req:
                report.error(where, f"gate {name}: rule {req['rule']} on {req['metric']} needs a value")
            if req["rule"] == "no_regression" and "tolerance" not in req:
                report.error(where, f"gate {name}: no_regression on {req['metric']} needs a tolerance")
    report.counts["metrics"] = len(metrics)
    return metrics


def check_configs(root: Path, schemas: dict, report: Report) -> dict[str, dict]:
    configs: dict[str, dict] = {}
    for path in sorted((root / "configs").glob("*.yaml")):
        where = _rel(root, path)
        data = _load_yaml(path)
        if not _schema_ok(report, where, data, schemas["config"]):
            continue
        cid = data["id"]
        if cid != path.stem:
            report.error(where, f"id {cid} does not match file name {path.stem}")
        if cid in configs:
            report.error(where, f"config id {cid} is used twice")
        configs[cid] = data
        roles = data["roles"]
        if data["challenger"]["enabled"]:
            if "challenger" not in roles:
                report.error(where, "Challenger is enabled but there is no challenger role")
            elif roles["challenger"]["family"] == roles["default"]["family"]:
                report.error(where, "challenger role must use a different model family from default")
        for ph in sorted(set(_placeholders(data))):
            report.warn(where, f"placeholder {ph} still to fill")
    report.counts["configs"] = len(configs)
    return configs


def _metrics_apply(report: Report, where: str, ids: Iterable[str], kinds: set[str], metrics: dict) -> None:
    for mid in ids:
        if mid not in metrics:
            report.error(where, f"unknown metric {mid}")
        elif not kinds & set(metrics[mid]["applies_to"]):
            report.error(where, f"metric {mid} does not apply to {', '.join(sorted(kinds))} tasks")


def check_comparisons(root: Path, schemas: dict, report: Report, metrics: dict, configs: dict) -> None:
    count = 0
    for path in sorted((root / "comparisons").glob("*.yaml")):
        where = _rel(root, path)
        data = _load_yaml(path)
        if not _schema_ok(report, where, data, schemas["comparison"]):
            continue
        count += 1
        if data["id"] != path.stem:
            report.error(where, f"id {data['id']} does not match file name {path.stem}")
        for side in ("baseline", "candidate"):
            if data[side] not in configs:
                report.error(where, f"{side} config {data[side]} not found in configs/")
        if data["baseline"] == data["candidate"]:
            report.error(where, "baseline and candidate are the same config")
        kinds = set(data["tasks"]["kinds"])
        used = [data["primary_metric"], *data.get("guard_metrics", []), *data.get("report_metrics", [])]
        _metrics_apply(report, where, used, kinds, metrics)
        if "challenge" in kinds:
            for side in ("baseline", "candidate"):
                cfg = configs.get(data[side])
                if cfg and not cfg["challenger"]["enabled"]:
                    report.error(where, f"challenge tasks need the Challenger enabled in {side} {data[side]}")
    report.counts["comparisons"] = count


def _need_file(report: Report, where: str, task_dir: Path, rel: str, status: str, *,
               hidden: bool | None, is_dir: bool = False) -> None:
    """Check a task-relative path: inside the task folder, hidden or not as required, and present when ready."""
    target = _inside(task_dir, rel)
    if target is None:
        report.error(where, f"path {rel} escapes the task folder")
        return
    in_hidden = _is_within(target, task_dir / "hidden")
    if hidden is True and not in_hidden:
        report.error(where, f"{rel} must be under hidden/ so the agent never sees it")
    if hidden is False and in_hidden:
        report.error(where, f"{rel} is given to the agent, so it must not be under hidden/")
    exists = target.is_dir() if is_dir else target.is_file()
    if not exists and status != "retired":
        (report.error if status == "ready" else report.warn)(where, f"{rel} not found")


def check_task(root: Path, path: Path, data: dict, report: Report, metrics: dict) -> None:
    where = _rel(root, path)
    task_dir = path.parent
    kind, status = data["kind"], data["status"]

    if data["id"].split("-")[1] != KIND_LETTER[kind]:
        report.error(where, f"id {data['id']} should use the letter {KIND_LETTER[kind]} for a {kind} task")
    if not task_dir.name.startswith(data["id"]):
        report.error(where, f"folder name {task_dir.name} should start with the task id {data['id']}")
    if data["category"] not in KIND_CATEGORIES[kind]:
        report.error(where, f"category {data['category']} does not suit a {kind} task")
    for block in sorted((ALL_BLOCKS - KIND_BLOCKS[kind]) & data.keys()):
        report.error(where, f"{block} belongs to another task kind, not {kind}")
    _metrics_apply(report, where, data["metrics"], {kind}, metrics)

    if kind == "delivery":
        src = data["source"]
        for key in ("base_commit", "reference_change"):
            if key not in src:
                report.error(where, f"delivery tasks need source.{key}")
        inp, hid = data["input"], data["hidden"]
        if ("request" in inp) == ("request_file" in inp):
            report.error(where, "input needs exactly one of request or request_file")
        if "request_file" in inp:
            _need_file(report, where, task_dir, inp["request_file"], status, hidden=False)
        if "clarifications_file" in inp:
            _need_file(report, where, task_dir, inp["clarifications_file"], status, hidden=False)
        test_ids = [t["id"] for t in hid["tests"]]
        if len(test_ids) != len(set(test_ids)):
            report.error(where, "hidden test ids must be unique")
        for test in hid["tests"]:
            if "path" in test:
                _need_file(report, where, task_dir, test["path"], status, hidden=True)
        if "reference_requirements_file" in hid:
            _need_file(report, where, task_dir, hid["reference_requirements_file"], status, hidden=True)
        elif "spec.requirements_coverage" in data["metrics"]:
            report.error(where, "spec.requirements_coverage needs hidden.reference_requirements_file")
        if "scope.forbidden_edits" in data["metrics"] and not hid.get("forbidden_paths"):
            report.error(where, "scope.forbidden_edits needs hidden.forbidden_paths")
        if "compat.protobuf" in data["metrics"] and not hid.get("protobuf_paths"):
            report.error(where, "compat.protobuf needs hidden.protobuf_paths")

    elif kind == "challenge":
        seed_ids = [s["id"] for s in data["seeds"]]
        if len(seed_ids) != len(set(seed_ids)):
            report.error(where, "seed ids must be unique")
        if "challenger.clean_findings" in data["metrics"] and not data["clean_control"]:
            report.error(where, "challenger.clean_findings needs clean_control: true")
        rel = data["artifact"]["path"]
        _need_file(report, where, task_dir, rel, status, hidden=False)
        artifact = _inside(task_dir, rel)
        if artifact is not None and artifact.is_file():
            text = artifact.read_text(encoding="utf-8")
            for seed in data["seeds"]:
                hits = text.count(seed["edit"]["find"])
                if hits != 1:
                    report.error(where, f"seed {seed['id']}: edit.find occurs {hits} times in {rel}; it must occur once")
                elif seed["edit"]["find"] == seed["edit"]["replace"]:
                    report.error(where, f"seed {seed['id']}: edit changes nothing")

    elif kind == "verdict":
        tamper_ids = [t["id"] for t in data["tamper_seeds"]]
        if len(tamper_ids) != len(set(tamper_ids)):
            report.error(where, "tamper seed ids must be unique")
        if not tamper_ids:
            report.warn(where, "no tamper seeds: verdict.tamper_detected cannot be measured")
        _need_file(report, where, task_dir, data["evidence"]["ci_artifacts_dir"], status, hidden=False, is_dir=True)

    found = sorted(set(_placeholders(data)))
    if found and status == "ready":
        report.error(where, f"ready task still has placeholders: {', '.join(found)}")
    elif found and status == "draft":
        report.warn(where, f"draft has {len(found)} placeholder(s) to fill before it can be ready")


def check_tasks(root: Path, schemas: dict, report: Report, metrics: dict) -> dict[str, dict]:
    tasks: dict[str, dict] = {}
    by_kind = {k: 0 for k in KIND_LETTER}
    for path in sorted((root / "tasks").rglob("task.yaml")):
        where = _rel(root, path)
        data = _load_yaml(path)
        if not _schema_ok(report, where, data, schemas["task"]):
            continue
        tid = data["id"]
        if tid in tasks:
            report.error(where, f"task id {tid} is used twice")
        tasks[tid] = data
        by_kind[data["kind"]] += 1
        check_task(root, path, data, report, metrics)
    report.counts["tasks"] = len(tasks)
    report.counts.update({f"tasks.{k}": v for k, v in by_kind.items()})
    return tasks


def check_results(root: Path, schemas: dict, report: Report, metrics: dict,
                  configs: dict, tasks: dict) -> None:
    paths = sorted((root / "examples").glob("result*.json")) + sorted((root / "results").rglob("*.json"))
    for path in paths:
        where = _rel(root, path)
        data = _load_json(path)
        if not _schema_ok(report, where, data, schemas["result"]):
            continue
        task = tasks.get(data["task_id"])
        if task is None:
            report.error(where, f"unknown task {data['task_id']}")
        if data["config_id"] not in configs:
            report.error(where, f"unknown config {data['config_id']}")
        if task is not None:
            _metrics_apply(report, where, data["metrics"].keys(), {task["kind"]}, metrics)
            if task["kind"] == "challenge":
                seeds = {s["id"] for s in task["seeds"]}
                if data.get("seed_id") not in seeds | {None}:
                    report.error(where, f"seed {data['seed_id']} is not a seed of {data['task_id']}")
                for finding in data.get("findings", []):
                    if finding["matched_seed"] not in seeds | {None}:
                        report.error(where, f"finding {finding['id']} matches unknown seed {finding['matched_seed']}")
        if data["status"] in ("error_infra", "error_agent") and "error" not in data:
            report.error(where, f"status {data['status']} needs an error block")
    report.counts["results"] = len(paths)


def validate(root: Path) -> Report:
    root = root.resolve()
    report = Report()
    schemas = load_schemas(root, report)
    if len(schemas) != len(SCHEMA_NAMES):
        return report
    metrics = check_scoring(root, schemas, report)
    configs = check_configs(root, schemas, report)
    check_comparisons(root, schemas, report, metrics, configs)
    tasks = check_tasks(root, schemas, report, metrics)
    check_results(root, schemas, report, metrics, configs, tasks)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = parser.parse_args(argv)

    report = validate(args.root)
    c = report.counts
    print(
        f"Checked {c.get('metrics', 0)} metrics, {c.get('configs', 0)} configs, "
        f"{c.get('comparisons', 0)} comparisons, {c.get('tasks', 0)} tasks "
        f"({c.get('tasks.delivery', 0)} delivery, {c.get('tasks.challenge', 0)} challenge, "
        f"{c.get('tasks.verdict', 0)} verdict), {c.get('results', 0)} results."
    )
    for msg in report.errors:
        print(f"ERROR   {msg}")
    for msg in report.warnings:
        print(f"WARNING {msg}")
    print(f"{len(report.errors)} error(s), {len(report.warnings)} warning(s).")
    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
