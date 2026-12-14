#!/usr/bin/env python3
"""Run a challenge task through Inspect AI, write ASEF result records, validate them and summarize.

From the asef-eval folder:

    python spike/inspect_challenge/run_spike.py                       # scripted stub, no API key needed
    python spike/inspect_challenge/run_spike.py --model <provider/model>  # a real, approved model

Inspect reads the provider's API key from the usual environment variable, e.g. ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from inspect_ai import eval as inspect_eval

SPIKE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SPIKE_DIR))
from asef_challenge import ROOT, asef_challenge, load_yaml  # noqa: E402
from to_results import convert  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import validate  # noqa: E402

DEFAULT_TASK = "tasks/demo/DEMO-C-0001-trendlog-spec-seeds"


def pass_hat_k(passes: int, trials: int, k: int) -> float | None:
    """Probability that k trials drawn without replacement all pass."""
    if trials < k:
        return None
    return math.comb(passes, k) / math.comb(trials, k)


def summarize(records: list[dict], k: int) -> str:
    by_sample: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_sample[r["seed_id"] or "clean"].append(r)

    lines = [f"{'sample':<8} {'trials':>6} {'pass':>5} {'pass^' + str(k):>7}  findings per trial"]
    for sample_id in sorted(by_sample, key=lambda s: (s == "clean", s)):
        rs = by_sample[sample_id]
        passes = sum(r["status"] == "pass" for r in rs)
        phk = pass_hat_k(passes, len(rs), k)
        counts = ", ".join(str(len(r.get("findings", []))) for r in sorted(rs, key=lambda r: r["trial"]))
        lines.append(f"{sample_id:<8} {len(rs):>6} {passes:>5} {('-' if phk is None else f'{phk:.2f}'):>7}  {counts}")

    seeded = [r for r in records if r["seed_id"]]
    recall = sum(r["metrics"].get("challenger.seed_recall") or 0 for r in seeded) / len(seeded) if seeded else None
    rates = [r["metrics"]["challenger.evidence_rate"] for r in records
             if r["metrics"].get("challenger.evidence_rate") is not None]
    pending = sum(f["adjudication"] == "pending" for r in records for f in r.get("findings", []))
    statuses = defaultdict(int)
    for r in records:
        statuses[r["status"]] += 1
    tokens = sum(r["cost"]["tokens_in"] + r["cost"]["tokens_out"] for r in records)
    usd = [r["cost"]["usd"] for r in records]

    lines += [
        "",
        f"seed recall (mean over seeded trials): {recall:.2f}" if recall is not None else "seed recall: n/a",
        f"evidence rate (mean over trials with findings): {sum(rates) / len(rates):.2f}" if rates else "evidence rate: n/a",
        f"findings awaiting human adjudication: {pending}",
        "trial statuses: " + ", ".join(f"{s} {n}" for s, n in sorted(statuses.items())),
        f"tokens: {tokens}; cost: " + (f"${sum(usd):.4f}" if all(u is not None for u in usd) else "not reported by the provider"),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", default=DEFAULT_TASK, help="task folder, relative to asef-eval")
    parser.add_argument("--config", default="asef-bundle", help="config id under configs/")
    parser.add_argument("--model", default="asef-stub/scripted", help="Inspect model for the Challenger")
    parser.add_argument("--trials", type=int, help="override the task's trials")
    parser.add_argument("--log-dir", type=Path, default=SPIKE_DIR / "logs")
    parser.add_argument("--results-root", type=Path, default=ROOT,
                        help="folder whose results/ receives the records (default: asef-eval)")
    args = parser.parse_args(argv)

    logs = inspect_eval(
        asef_challenge(task_dir=args.task, config=args.config, trials=args.trials),
        model=args.model,
        model_roles={"challenger": args.model},
        log_dir=str(args.log_dir),
        display="none",
    )
    log = logs[0]
    print(f"Inspect run {log.eval.run_id}: {log.status}; log at {log.location}")
    if log.status != "success":
        print(log.error.message if log.error else "no error message")
        return 1

    paths = convert(log.location, out_root=args.results_root)
    records = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    print(f"Wrote {len(paths)} result records under {paths[0].parent}\n")

    k = load_yaml(ROOT / "scoring" / "scoring.yaml")["aggregation"]["reliability"]["k"]
    print(summarize(records, k))
    if args.model.startswith("asef-stub/"):
        print("\nNOTE: scripted stub model. These numbers test the pipeline, not any Challenger.")

    report = validate.validate(args.results_root)
    result_errors = [e for e in report.errors if e.startswith("results/")]
    print(f"\nValidator on result records: {len(result_errors)} error(s)")
    for e in result_errors:
        print(f"ERROR   {e}")
    return 1 if result_errors else 0


if __name__ == "__main__":
    sys.exit(main())
