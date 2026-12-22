"""The alert agent: rule-based alerts, worded by one LLM call when there are any."""

import re

from agentweather import alerts as rules
from agentweather.agents.state import Deps, RunState
from agentweather.llm.client import TEMPLATE_LEVEL


AGENT = "alert_agent"


def wording_prompt(alerts: list[dict]) -> str:
    lines = [
        f"{number}. level {a['level']}; {a['reason']} Hours (Karachi time): {a['hours']}."
        for number, a in enumerate(alerts, start=1)
    ]
    return (
        "You write weather and air-quality alerts for people in Karachi. Rewrite each alert "
        "below as one short, plain sentence for the public. Use only the facts and numbers "
        f"given; add nothing. Answer with exactly {len(alerts)} lines, each starting with its "
        "number and a full stop, and nothing else.\n\n" + "\n".join(lines)
    )


def parse_lines(text: str, count: int) -> list[str] | None:
    """The numbered lines of an answer, or None unless there is exactly one per alert."""
    found = {}
    for line in text.splitlines():
        match = re.match(r"\s*(\d+)[.)]\s*(.+\S)", line)
        if match:
            found[int(match.group(1))] = match.group(2).strip()
    if sorted(found) != list(range(1, count + 1)):
        return None
    return [found[number] for number in range(1, count + 1)]


def run(state: RunState, deps: Deps) -> dict:
    forecast = state.get("forecast")
    if forecast is None:
        return {"alerts": [], "problems": ["alert: skipped, there is no forecast"]}
    alerts = rules.evaluate(forecast, created_at=int(deps.now().timestamp()))
    if not alerts:
        return {"alerts": []}

    templates = [a["message_text"] for a in alerts]
    fallback = "\n".join(f"{number}. {text}" for number, text in enumerate(templates, start=1))
    generation = deps.generate(wording_prompt(alerts), AGENT, "alert_wording", fallback)
    texts = templates
    if generation.fallback_level < TEMPLATE_LEVEL:
        parsed = parse_lines(generation.text, len(alerts))
        if parsed is None:
            deps.log.add_failure(AGENT, "alert_wording", "WordingMismatch",
                                 generation.fallback_level, generation.provider, generation.model,
                                 generation.text[:500])
        else:
            texts = parsed
    # reason keeps the rule's own wording whatever the model said.
    rows = [a | {"message_text": text} for a, text in zip(alerts, texts)]
    deps.log.add("alert_log", rows)
    return {"alerts": rows}
