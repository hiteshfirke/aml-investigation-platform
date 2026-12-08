"""LLM criminal planner: a local model plays a money launderer and plans a scheme the bank will play out.

Plans are validated against the account pool, amount/offset/channel bounds; on failure retry once,
then fall back to a template built from a real IBM/SAML-D laundering pattern. Never on the hot path.
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from typing import Callable, Literal

import httpx

from live.profiles import PatternExample

TYPOLOGIES = ("FAN-OUT", "FAN-IN", "CYCLE", "SCATTER-GATHER", "GATHER-SCATTER", "STACK", "RANDOM", "BIPARTITE",
              "MULE-RING", "LAYERING")
MAX_AMOUNT_INR = 5e7  # 5 crore
MIN_STEPS, MAX_STEPS = 3, 60
PROMPT_EXAMPLES, PROMPT_EXAMPLE_STEPS = 3, 20
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "typology": {"type": "string"},
        "plan_text": {"type": "string"},
        "steps": {"type": "array", "items": {
            "type": "object",
            "properties": {"offset_minutes": {"type": "number"}, "from": {"type": "string"}, "to": {"type": "string"},
                           "amount_inr": {"type": "number"}, "channel": {"type": "string"}},
            "required": ["offset_minutes", "from", "to", "amount_inr", "channel"]}},
    },
    "required": ["typology", "plan_text", "steps"],
}


class PlanError(ValueError):
    """The LLM plan is malformed or breaks a bound."""


class PlannerUnavailable(RuntimeError):
    """The local model could not be reached or answered unusably."""


@dataclass
class Step:
    offset_minutes: float
    from_account: str
    to_account: str
    amount_inr: float
    channel: str


@dataclass
class Scheme:
    scheme_id: str
    typology: str
    steps: list[Step]
    plan_text: str
    source: Literal["llm", "template"]


def _new_id() -> str:
    return "SCH_" + uuid.uuid4().hex[:12]


def build_prompt(examples: list[PatternExample], pool: list[str], shell: dict | None, horizon_minutes: float) -> str:
    shown = []
    for ex in examples[:PROMPT_EXAMPLES]:
        shown.append({"typology": ex.typology, "steps": ex.steps[:PROMPT_EXAMPLE_STEPS]})
    shell_txt = f"\nYou control this offshore shell entity: {json.dumps(shell)}\n" if shell else ""
    return (
        "You are a money launderer inside a bank's customer base. Plan ONE laundering scheme that moves illicit money "
        "through accounts so it looks legitimate.\n"
        f"Pick a typology from: {', '.join(TYPOLOGIES)}.\n"
        f"Use ONLY these account ids (exact strings): {json.dumps(pool)}\n{shell_txt}"
        f"All steps must happen within {horizon_minutes:g} minutes of the start (offset_minutes between 0 and {horizon_minutes:g}).\n"
        "Channels: CHEQUE, INTERNAL, CARD, NEFT, CASH, RTGS, CRYPTO. Amounts are in INR, each > 0 and at most 50000000. "
        f"Use {MIN_STEPS} to {MAX_STEPS} steps.\n"
        "Real laundering patterns for inspiration (accounts are indices, amounts INR):\n"
        f"{json.dumps(shown)}\n"
        'Reply with JSON only: {"typology": str, "plan_text": str (short explanation), "steps": '
        '[{"offset_minutes": number, "from": account id, "to": account id, "amount_inr": number, "channel": str}]}'
    )


def validate_plan(raw: dict, pool: set[str], horizon_minutes: float, channels: set[str]) -> Scheme:
    if not isinstance(raw, dict) or not {"typology", "plan_text", "steps"} <= raw.keys():
        raise PlanError("plan must be an object with typology, plan_text, steps")
    steps_raw = raw["steps"]
    if not isinstance(steps_raw, list) or not MIN_STEPS <= len(steps_raw) <= MAX_STEPS:
        raise PlanError(f"need {MIN_STEPS}..{MAX_STEPS} steps")
    steps = []
    for i, s in enumerate(steps_raw):
        try:
            a, b, ch = s["from"], s["to"], s["channel"]
            off, amt = float(s["offset_minutes"]), float(s["amount_inr"])
        except (KeyError, TypeError, ValueError) as exc:
            raise PlanError(f"step {i} malformed: {exc!r}") from exc
        if a not in pool or b not in pool:
            raise PlanError(f"step {i} uses an account outside the pool")
        if not 0 < amt <= MAX_AMOUNT_INR:
            raise PlanError(f"step {i} amount out of range")
        if not 0 <= off <= horizon_minutes:
            raise PlanError(f"step {i} offset outside horizon")
        if ch not in channels:
            raise PlanError(f"step {i} unknown channel {ch!r}")
        steps.append(Step(off, a, b, amt, ch))
    return Scheme(_new_id(), str(raw["typology"]), steps, str(raw["plan_text"]), "llm")


def ollama_json(prompt: str, timeout_s: float = 120) -> dict:
    base = os.getenv("AML_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    body = {"model": os.getenv("AML_OLLAMA_MODEL", "qwen2.5:14b"), "stream": False, "format": PLAN_SCHEMA,
            "options": {"temperature": 0.8}, "messages": [{"role": "user", "content": prompt}]}
    try:
        r = httpx.post(f"{base}/api/chat", json=body, timeout=httpx.Timeout(timeout_s, connect=3))
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])
    except (httpx.HTTPError, ValueError, KeyError) as exc:  # connect/timeout/HTTP error/bad JSON envelope
        raise PlannerUnavailable(str(exc)) from exc


def template_scheme(example: PatternExample, pool: list[str], horizon_minutes: float, rng) -> Scheme:
    # ponytail: pool reuse is plain modulo; self-loops possible when example has more accounts than pool
    max_off = max(s["offset_minutes"] for s in example.steps)
    scale = min(1.0, 0.9 * horizon_minutes / max_off) if max_off > 0 else 1.0
    steps = [Step(s["offset_minutes"] * scale, pool[s["from_idx"] % len(pool)], pool[s["to_idx"] % len(pool)],
                  s["amount_inr"] * rng.uniform(0.85, 1.15), s["channel"]) for s in example.steps]
    return Scheme(_new_id(), example.typology, steps, f"Template {example.typology} scheme from real laundering pattern", "template")


def plan_scheme(llm: Callable[[str], dict], examples: list[PatternExample], pool: list[str], shell: dict | None,
                horizon_minutes: float, rng) -> Scheme:
    from live.profiles import IBM_CHANNELS  # channel set = project channels
    channels = set(IBM_CHANNELS.values())
    prompt = build_prompt(rng.sample(examples, min(PROMPT_EXAMPLES, len(examples))), pool, shell, horizon_minutes)
    for _ in range(2):
        try:
            return validate_plan(llm(prompt), set(pool), horizon_minutes, channels)
        except PlanError:
            continue
        except PlannerUnavailable:
            break
    fits = [e for e in examples if e.steps and len({s[k] for s in e.steps for k in ("from_idx", "to_idx")}) <= len(pool)]
    return template_scheme(rng.choice(fits or [e for e in examples if e.steps]), pool, horizon_minutes, rng)
