"""Convert an Inspect eval log of asef_challenge into ASEF trial result records.

One record per sample and epoch, following schema/result.schema.json, written to
results/<run_id>/<task_id>/<config_id>/<sample>-trial<epoch>.json under the asef-eval folder
(or another root). The validator checks every record under results/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import inspect_ai
from inspect_ai.log import EvalLog, EvalSample, read_eval_log

SPIKE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SPIKE_DIR))
from asef_challenge import (  # noqa: E402
    EVIDENCE_RATE, ROOT, SEED_RECALL, load_yaml, resolve_task_dir,
)

HARNESS_VERSION = f"inspect-spike-0.1 (inspect_ai {inspect_ai.__version__})"
SCORER = "challenge_scorer"


def _status(sample: EvalSample, score: Any, seeded: bool) -> tuple[str, dict | None]:
    if sample.error is not None:
        # Inspect records errors from the model API, the sandbox and the harness here.
        return "error_infra", {"class": "infra", "message": sample.error.message}
    if sample.limit is not None:
        return "timeout", None
    if score is None:
        return "error_infra", {"class": "infra", "message": "sample has no score"}
    if score.metadata.get("parse_error"):
        return "error_agent", {"class": "agent", "message": score.metadata["parse_error"]}
    if seeded:
        return ("pass" if score.value[SEED_RECALL] >= 1.0 else "fail"), None
    return "pass", None  # clean control has no critical metric; its findings await adjudication


def sample_record(log: EvalLog, sample: EvalSample, task: dict, config: dict, log_rel: str) -> dict:
    score = (sample.scores or {}).get(SCORER)
    seed_ids = sample.metadata.get("seed_ids", [])
    seeded = bool(seed_ids)
    status, error = _status(sample, score, seeded)

    usage = list((sample.model_usage or {}).values())
    tokens_in = sum(u.input_tokens for u in usage)
    tokens_out = sum(u.output_tokens for u in usage)
    costs = [u.total_cost for u in usage]
    usd = sum(costs) if costs and all(c is not None for c in costs) else None
    minutes = round((sample.total_time or 0.0) / 60, 4)

    values = score.value if score is not None else {}
    metrics: dict[str, Any] = {
        SEED_RECALL: values.get(SEED_RECALL),
        "challenger.clean_findings": None,  # set by a reviewer after adjudication
        EVIDENCE_RATE: values.get(EVIDENCE_RATE),
        "cost.usd": usd,
        "cost.wall_minutes": minutes,
    }
    metrics = {k: v for k, v in metrics.items() if k in task["metrics"]}

    findings = []
    for f in (score.metadata.get("findings", []) if score is not None else []):
        finding = {
            "id": f["id"], "severity": f["severity"], "text": f["text"],
            "matched_seed": f["matched_seed"],
            "adjudication": "valid" if f["matched_seed"] else "pending",
        }
        if f["location"]:
            finding["location"] = f["location"]
        findings.append(finding)

    models = sorted((sample.model_usage or {}).keys()) or [log.eval.model]
    record: dict[str, Any] = {
        "schema_version": "0.1",
        "run_id": log.eval.run_id,
        "task_id": task["id"],
        "config_id": config["id"],
        "trial": sample.epoch,
        "seed_id": seed_ids[0] if len(seed_ids) == 1 else None,
        "status": status,
        "started_at": sample.started_at or log.stats.started_at,
        "finished_at": sample.completed_at or log.stats.completed_at,
        "metrics": metrics,
        "cost": {
            "usd": usd, "wall_minutes": minutes, "tokens_in": tokens_in, "tokens_out": tokens_out,
            "human_interventions": 0,
        },
        "provenance": {
            "harness_version": HARNESS_VERSION,
            "speckit_version": config["speckit_version"],
            "bundle_version": (config.get("bundle") or {}).get("version"),
            "base_commit": task["source"].get("base_commit"),
            "models": {"challenger": ", ".join(models)},
        },
        "artifacts": {"transcript": f"{log_rel}#sample={sample.id}&epoch={sample.epoch}"},
        "findings": findings,
    }
    if error:
        record["error"] = error
    return record


def convert(log_path: str | Path, out_root: Path = ROOT) -> list[Path]:
    log = read_eval_log(str(log_path))
    args = log.eval.task_args
    task = load_yaml(resolve_task_dir(args["task_dir"]) / "task.yaml")
    config = load_yaml(ROOT / "configs" / f"{args.get('config', 'asef-bundle')}.yaml")
    try:
        log_rel = str(Path(log.location).resolve().relative_to(out_root.resolve()))
    except ValueError:
        log_rel = str(log.location)

    out_dir = out_root / "results" / log.eval.run_id / task["id"] / config["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for sample in log.samples or []:
        record = sample_record(log, sample, task, config, log_rel)
        path = out_dir / f"{sample.id}-trial{sample.epoch}.json"
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: to_results.py <inspect-log>")
    for p in convert(sys.argv[1]):
        print(p)
