"""The alert agent: rule-based alerts, worded by one LLM call when there are any."""

import re

from agentweather import alerts as rules
from agentweather.agents.report_agent import unsupported_number
from agentweather.agents.state import Deps, RunState
from agentweather.llm.client import TEMPLATE_LEVEL


AGENT = "alert_agent"


def wording_prompt(alerts: list[dict]) -> str:
    lines = [
        f"{number}. level {a['level']}; {a['reason']} Hours (Karachi time): {a['hours']}."
        for number, a in enumerate(alerts, start=1)
    ]
    wanted = "\n".join(f"<number>. {label}: <one sentence>" for label in rules.AUDIENCES)
    return (
        "You write weather and air-quality alerts for people in Karachi. For each alert "
        "below write three short, plain sentences: one for the general public, one for "
        "sensitive groups (children, older people, people with heart or lung conditions) "
        "and one for outdoor workers. Use only the facts and numbers given; add no other "
        "numbers and no medical claims. Answer with exactly these three lines per alert, "
        "starting with the alert's number, and nothing else:\n"
        f"{wanted}\n\n" + "\n".join(lines)
    )


def parse_lines(text: str, alerts: list[dict]) -> list[str] | None:
    """One three-line message per alert, or None if the answer cannot be used.

    Every alert needs all three labels, each with a finished sentence, and no
    number that is not in that alert's own facts.
    """
    labels = "|".join(rules.AUDIENCES)
    found = {}
    for line in text.splitlines():
        match = re.match(rf"\s*(\d+)[.)]\s*({labels}):\s*(.*[.!?])\s*$", line)
        if match:
            found[int(match.group(1)), match.group(2)] = match.group(3)
    messages = []
    for number, alert in enumerate(alerts, start=1):
        sentences = [found.get((number, label)) for label in rules.AUDIENCES]
        facts = f"{alert['reason']} {alert['hours']}"
        if None in sentences or unsupported_number(" ".join(sentences), facts):
            return None
        messages.append(rules.audience_text(sentences))
    return messages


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
        parsed = parse_lines(generation.text, alerts)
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
