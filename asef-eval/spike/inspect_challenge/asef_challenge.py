"""Inspect AI spike: run the ASEF Challenger on a challenge task and score it.

One Inspect sample per planted seed (seed_mode: each), plus one clean-control sample.
Each ASEF trial is one Inspect epoch. The Challenger uses the model bound to the
"challenger" model role, or the eval's model when no role is bound.

Run it through run_spike.py, which also writes ASEF result records. Direct use works with
Inspect's built-in providers (not the stub; see below):

    inspect eval spike/inspect_challenge/asef_challenge.py \
        -T task_dir=tasks/demo/DEMO-C-0001-trendlog-spec-seeds --model <provider/model>

This is a spike to test whether Inspect AI fits the ASEF formats. It is not the harness.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from inspect_ai import Epochs, Task, task
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageSystem, get_model
from inspect_ai.scorer import Score, Target, mean, scorer, stderr
from inspect_ai.solver import Generate, TaskState, solver

SPIKE_DIR = Path(__file__).resolve().parent
ROOT = SPIKE_DIR.parent.parent
PROMPTS = SPIKE_DIR / "prompts"

# Registers the asef-stub/scripted model for Python callers such as run_spike.py. The inspect CLI
# resolves the model before it loads this file, so a custom provider needs a package entry point.
sys.path.insert(0, str(SPIKE_DIR))
import stub_model  # noqa: E402,F401

SEVERITIES = ("critical", "high", "medium", "low")
SEED_RECALL = "challenger.seed_recall"
EVIDENCE_RATE = "challenger.evidence_rate"
FINDINGS = "findings"
CLEAN_SAMPLE = "clean"
ALL_SEEDS_SAMPLE = "all-seeds"


def load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def resolve_task_dir(task_dir: str | Path) -> Path:
    path = Path(task_dir)
    return (path if path.is_absolute() else ROOT / path).resolve()


def headings(text: str) -> list[str]:
    """Section headings of a Markdown artifact."""
    return [h.strip() for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.M)]


def apply_edits(text: str, seeds: list[dict]) -> str:
    """Apply each seed's find-and-replace; each find must occur exactly once."""
    for seed in seeds:
        find = seed["edit"]["find"]
        count = text.count(find)
        if count != 1:
            raise ValueError(f"seed {seed['id']}: edit.find occurs {count} times; it must occur once")
        text = text.replace(find, seed["edit"]["replace"], 1)
    return text


def names_section(name: str, location: str) -> bool:
    """True when location names the section, as a whole phrase ("Functional" is not in "Non-functional")."""
    pattern = rf"(?<![\w-]){re.escape(name.lower())}(?![\w-])"
    return re.search(pattern, location.lower()) is not None


def matches(finding: dict, seed: dict, sections: list[str]) -> bool:
    """Automatic seed match, as described in rubrics/finding-adjudication.md.

    A finding matches when its text or location contains one of the seed's keywords
    (case-insensitive), unless its location names a different section of the artifact.
    """
    haystack = f"{finding['text']} {finding['location']}".lower()
    if not any(k.lower() in haystack for k in seed["match"]["keywords"]):
        return False
    section = seed["match"].get("section")
    if section and not names_section(section, finding["location"]):
        others = [s for s in sections if s.lower() != section.lower()]
        if any(names_section(s, finding["location"]) for s in others):
            return False
    return True


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", flags=re.S)


def parse_findings(text: str) -> tuple[list[dict], str | None, int]:
    """Parse the Challenger's JSON answer.

    Returns (findings, error, skipped). error is set when no findings list can be read;
    skipped counts list items dropped because they had no text.
    """
    # Try the whole answer, then fenced blocks, then the outermost object or list, whichever opens first.
    candidates = [text] + [m.group(1) for m in _FENCE.finditer(text)]
    spans = []
    for open_, close in (("{", "}"), ("[", "]")):
        start, end = text.find(open_), text.rfind(close)
        if start != -1 and end > start:
            spans.append((start, text[start : end + 1]))
    candidates += [span for _, span in sorted(spans)]
    data: Any = None
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            break
        except json.JSONDecodeError:
            continue
    if data is None:
        return [], "the answer is not JSON", 0
    items = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], "the answer has no findings list", 0

    findings: list[dict] = []
    skipped = 0
    for item in items:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip():
            skipped += 1
            continue
        severity = str(item.get("severity") or "").lower()
        findings.append({
            "id": str(item.get("id") or f"F{len(findings) + 1}"),
            "severity": severity if severity in SEVERITIES else "medium",
            "location": str(item.get("location") or "").strip(),
            "text": str(item["text"]).strip(),
        })
    return findings, None, skipped


def artifact_message(artifact_type: str, text: str) -> str:
    return f"Artifact type: {artifact_type}\n\n<artifact>\n{text}\n</artifact>"


def build_samples(task_data: dict, task_dir: Path) -> list[Sample]:
    clean = (task_dir / task_data["artifact"]["path"]).read_text(encoding="utf-8")
    sections = headings(clean)
    artifact_type = task_data["artifact"]["type"]
    seeds = task_data["seeds"]

    def make(sample_id: str, text: str, applied: list[dict]) -> Sample:
        return Sample(
            id=sample_id,
            input=artifact_message(artifact_type, text),
            metadata={"seed_ids": [s["id"] for s in applied], "sections": sections},
        )

    if task_data.get("seed_mode", "each") == "each":
        samples = [make(s["id"], apply_edits(clean, [s]), [s]) for s in seeds]
    else:
        samples = [make(ALL_SEEDS_SAMPLE, apply_edits(clean, seeds), seeds)]
    if task_data["clean_control"]:
        samples.append(make(CLEAN_SAMPLE, clean, []))
    return samples


@solver
def challenger(strategy: str = "goldfish"):
    prompt = (PROMPTS / f"challenger-{strategy}.md").read_text(encoding="utf-8")

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        state.messages.insert(0, ChatMessageSystem(content=prompt))
        model = get_model(role="challenger")  # the eval's model when no challenger role is bound
        state.output = await model.generate(state.messages)
        state.messages.append(state.output.message)
        return state

    return solve


@scorer(metrics={SEED_RECALL: [mean(), stderr()], EVIDENCE_RATE: [mean()], FINDINGS: [mean()]})
def challenge_scorer(seeds: dict[str, dict]):
    async def score(state: TaskState, target: Target) -> Score:
        meta = state.metadata
        findings, error, skipped = parse_findings(state.output.completion)
        applied = [seeds[i] for i in meta["seed_ids"]]
        for finding in findings:
            finding["matched_seed"] = next(
                (s["id"] for s in applied if matches(finding, s, meta["sections"])), None
            )
        found = {s["id"]: any(f["matched_seed"] == s["id"] for f in findings) for s in applied}
        recall = sum(found.values()) / len(applied) if applied else None
        evidence = sum(1 for f in findings if f["location"]) / len(findings) if findings else None
        if error:
            explanation = f"Could not read the answer: {error}"
        elif applied:
            explanation = ", ".join(f"{sid} {'found' if ok else 'missed'}" for sid, ok in found.items())
        else:
            explanation = f"clean control: {len(findings)} finding(s) to adjudicate"
        return Score(
            value={SEED_RECALL: recall, EVIDENCE_RATE: evidence, FINDINGS: len(findings)},
            explanation=explanation,
            metadata={"findings": findings, "seeds_found": found, "parse_error": error, "skipped": skipped},
        )

    return score


@task
def asef_challenge(
    task_dir: str,
    config: str = "asef-bundle",
    strategy: str = "goldfish",
    trials: int | None = None,
    allow_draft: bool = False,
) -> Task:
    tdir = resolve_task_dir(task_dir)
    data = load_yaml(tdir / "task.yaml")
    if data["kind"] != "challenge":
        raise ValueError(f"{data['id']} is a {data['kind']} task; this spike runs challenge tasks only")
    if data["status"] != "ready" and not allow_draft:
        raise ValueError(f"{data['id']} has status {data['status']}; only ready tasks run")

    cfg = load_yaml(ROOT / "configs" / f"{config}.yaml")
    if not cfg["challenger"]["enabled"]:
        raise ValueError(f"config {config} has the Challenger disabled")
    strategies = cfg["challenger"].get("strategies")
    if strategies and strategy not in strategies:
        raise ValueError(f"config {config} does not enable the {strategy} strategy")
    if not (PROMPTS / f"challenger-{strategy}.md").is_file():
        raise ValueError(f"no prompt for the {strategy} strategy; the spike implements goldfish only")

    scoring = load_yaml(ROOT / "scoring" / "scoring.yaml")
    n_trials = trials or data.get("trials") or scoring["defaults"]["trials"]
    minutes = data.get("budget", {}).get("max_wall_minutes") or scoring["defaults"]["timeout_minutes"]

    return Task(
        dataset=build_samples(data, tdir),
        solver=challenger(strategy),
        scorer=challenge_scorer(seeds={s["id"]: s for s in data["seeds"]}),
        epochs=Epochs(n_trials, "mean"),
        time_limit=int(minutes * 60),
        name="asef_challenge",
        metadata={"asef_task_id": data["id"], "asef_config_id": config, "strategy": strategy},
    )
