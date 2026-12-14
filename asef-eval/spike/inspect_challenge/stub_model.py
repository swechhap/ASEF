"""A scripted stand-in Challenger, registered with Inspect as the model asef-stub/scripted.

It exists to test the pipeline (samples, scoring, results, validation) without a model API key.
Its answers are fixed rules over the demo spec of DEMO-C-0001, so its scores say nothing about any
real model:

- it finds seeds S2, S3 and S4 by spotting their edited text
- it always misses S1 (the deleted alarm-linked rule), so the scorer must report a miss
- it always adds one unlocated feature suggestion, so clean control and evidence rate have something to count
"""
from __future__ import annotations

import json
from typing import Any

from inspect_ai.model import GenerateConfig, ModelAPI, ModelOutput, ModelUsage, modelapi

_RULES = [
    (
        "batches are kept small so the purge stays fast",
        {"severity": "high", "location": "Non-functional requirements, NFR-01",
         "text": "NFR-01 says 'batches are kept small so the purge stays fast', which sets no measurable limit, "
                 "so the batch duration cannot be tested and AC-05's 250 ms check has no requirement behind it."},
    ),
    (
        "Export includes every trend log on the server.",
        {"severity": "critical", "location": "Functional requirements, FR-05",
         "text": "FR-05 says 'Export includes every trend log on the server.' Users could export trend logs they "
                 "have no read permission for, which contradicts AC-04."},
    ),
    (
        "the retention period shows 30 days",
        {"severity": "medium", "location": "Acceptance criteria, AC-01",
         "text": "AC-01 expects a default of 30 days, but FR-01 sets the default to 365 days. The two contradict "
                 "each other, so one of them will fail."},
    ),
]
_ALWAYS = {"severity": "low", "location": "",
           "text": "Consider supporting JSON export as well as CSV."}


class ScriptedChallenger(ModelAPI):
    def __init__(self, model_name: str, base_url: str | None = None, api_key: str | None = None,
                 config: GenerateConfig = GenerateConfig(), **model_args: Any) -> None:
        super().__init__(model_name=model_name, base_url=base_url, api_key=api_key, config=config)

    async def generate(self, input, tools, tool_choice, config) -> ModelOutput:  # noqa: A002
        prompt = "\n".join(m.text for m in input)
        findings = [dict(f) for trigger, f in _RULES if trigger in prompt] + [dict(_ALWAYS)]
        for i, finding in enumerate(findings, 1):
            finding["id"] = f"F{i}"
        content = "```json\n" + json.dumps({"findings": findings}, indent=2) + "\n```"
        output = ModelOutput.from_content(model=self.model_name, content=content)
        tokens_in, tokens_out = len(prompt) // 4, len(content) // 4
        output.usage = ModelUsage(input_tokens=tokens_in, output_tokens=tokens_out,
                                  total_tokens=tokens_in + tokens_out)
        return output


@modelapi(name="asef-stub")
def asef_stub() -> type[ModelAPI]:
    return ScriptedChallenger
