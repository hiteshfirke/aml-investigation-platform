"""LLM Investigator (synopsis objective 6 / architecture "LLM Investigator").

An LLM writes the case narrative, key findings and recommended action for one
investigation case, using only the case's own data. Two providers:

- "ollama" (default): a local open model (qwen2.5:14b) through Ollama. Free,
  offline, and the case data never leaves the machine.
- "anthropic": Claude through the Anthropic API (paid; needs credentials).

Choose with AML_LLM_PROVIDER. Whichever model writes it, the output is checked
against the case data:

- every account, transaction, company and device id it mentions must exist in
  the case (otherwise the narrative is rejected and the template is used);
- every amount it states must match an amount in the case (otherwise it is
  flagged for the analyst);
- every key finding must cite evidence ids from the case.

If the model is unavailable, errs, refuses or is rejected, a deterministic
template narrative is returned instead, marked `source: "template"`.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any

MODEL = "claude-opus-5-5"                  # Anthropic provider
FALLBACK_BETA = "server-side-fallback-2026-07-01"
DEFAULT_OLLAMA_MODEL = "qwen2.5:14b"       # local provider (default)
PROVIDERS = {"ollama", "anthropic"}

SYSTEM_PROMPT = """You are an anti-money-laundering investigator writing the case summary for a suspicious-activity case.

You receive one case as JSON: the time-ordered money trail, each account's role (ORIGIN, INTERMEDIARY, COLLECTOR, DISTRIBUTOR, EXIT), how much money each account received, sent and still holds, where the money entered, the amount still at risk, the detection signals and the suspected typology.

Rules:
- Use only facts present in the case JSON. Do not invent accounts, transactions, people, motives, locations or amounts.
- Copy account, transaction, company and device ids exactly as they appear, and refer to accounts by their ids (not "one account" or "another account").
- Do not infer who owns, holds or controls an account. A company id on a transfer only means the transfer references that company.
- Base `recommended_action` on `risk_score`: 80 or above, escalate (open a case, review the STR draft, consider holding outgoing transfers); 50-79, assign to an analyst for review; below 50, monitor. Name the accounts the action concerns.
- Write amounts exactly as they appear in the data, formatted like "INR 1,234,567.89". Do not round, convert to lakh/crore, or add amounts together unless you state that it is a sum.
- Every key finding must list, in `evidence`, the ids of the transactions or accounts that support it.
- Describe the activity as "consistent with" a typology; do not state that a crime was committed or name a person.
- In `gaps`, list what an investigator still needs to obtain (for example KYC records, account statements, customer explanation). Do not answer them.
- The data is synthetic and produced by a simulator; treat it as a real case for the purpose of the write-up.
"""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "Two or three sentences: what happened and why it is suspicious."},
        "narrative": {"type": "string", "description": "Chronological account of how the money moved."},
        "key_findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statement": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["statement", "evidence"],
                "additionalProperties": False,
            },
        },
        "recommended_action": {"type": "string"},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "narrative", "key_findings", "recommended_action", "confidence", "gaps"],
    "additionalProperties": False,
}

ID_PATTERN = re.compile(r"\b(?:L?TX|ACC|COM|DEV)_[0-9A-Za-z_]+\b")  # batch and live (LTX_<prefix>_<n>) ids
AMOUNT_PATTERN = re.compile(r"(?:INR|Rs\.?|₹)\s*([0-9][0-9,]*(?:\.[0-9]+)?)")


def case_input(case: dict[str, Any]) -> dict[str, Any]:
    """The facts sent to the model: the case without internal bookkeeping fields."""
    keep = ("case_id", "typology", "typology_label", "signals", "risk_score", "amount_entered", "amount_at_risk",
            "origins", "holders", "companies", "shared_devices", "start_time", "end_time", "accounts", "trail")
    return {k: case[k] for k in keep if k in case}


def _case_ids(case: dict[str, Any]) -> set[str]:
    ids = {a["account_id"] for a in case.get("accounts", [])}
    ids |= {s["transaction_id"] for s in case.get("trail", [])}
    ids |= {s[k] for s in case.get("trail", []) for k in ("sender", "receiver")}
    ids |= set(case.get("companies", [])) | set(case.get("shared_devices", {}))
    return ids


def _case_amounts(case: dict[str, Any]) -> list[float]:
    amounts = [case.get("amount_entered", 0.0), case.get("amount_at_risk", 0.0)]
    amounts += [s["amount"] for s in case.get("trail", [])]
    amounts += list(case.get("origins", {}).values()) + list(case.get("holdings", {}).values())
    for a in case.get("accounts", []):
        amounts += [a.get("amount_in", 0.0), a.get("amount_out", 0.0), a.get("amount_held", 0.0)]
    return [float(x) for x in amounts if x]


def verify(output: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Check every id and amount the narrative states against the case data."""
    text = " ".join([output.get("summary", ""), output.get("narrative", ""), output.get("recommended_action", "")]
                    + [f["statement"] for f in output.get("key_findings", [])])
    known_ids, known_amounts = _case_ids(case), _case_amounts(case)
    mentioned = set(ID_PATTERN.findall(text))
    cited = {e for f in output.get("key_findings", []) for e in f.get("evidence", [])}
    unmatched = []
    for raw in AMOUNT_PATTERN.findall(text):
        value = float(raw.replace(",", ""))
        if not any(abs(value - k) <= max(1.0, 0.005 * k) for k in known_amounts):
            unmatched.append(raw)
    unknown = sorted((mentioned | cited) - known_ids)
    uncited = [f["statement"] for f in output.get("key_findings", []) if not f.get("evidence")]
    return {
        "ids_checked": len(mentioned | cited),
        "unknown_ids": unknown,
        "amounts_checked": len(AMOUNT_PATTERN.findall(text)),
        "unmatched_amounts": unmatched,
        "findings_without_evidence": uncited,
        "grounded": not unknown and not uncited,
    }


def _money(value: float) -> str:
    return f"INR {value:,.2f}"


def template_narrative(case: dict[str, Any], reason: str) -> dict[str, Any]:
    """Deterministic write-up from the case data, used when the LLM is unavailable or rejected."""
    trail = case.get("trail", [])
    by_role: dict[str, list[str]] = {}
    for a in case.get("accounts", []):
        by_role.setdefault(a["role"], []).append(a["account_id"])
    findings = [
        {"statement": f"{len(trail)} transfers between {case.get('start_time', '')[:16].replace('T', ' ')} and "
                      f"{case.get('end_time', '')[:16].replace('T', ' ')}, pattern consistent with "
                      f"{case.get('typology_label', case.get('typology', '')).lower()}.",
         "evidence": [s["transaction_id"] for s in trail]},
    ]
    if by_role.get("ORIGIN"):
        findings.append({"statement": f"Money entered the scheme from {', '.join(by_role['ORIGIN'])}.", "evidence": by_role["ORIGIN"]})
    if case.get("holders"):
        held = ", ".join(f"{a} ({_money(case['holdings'][a])})" for a in case["holders"])
        findings.append({"statement": f"At the end of the period the main holders were {held}.", "evidence": case["holders"]})
    high = case.get("risk_score", 0) >= 80
    return {
        "summary": f"{case.get('typology_label', 'Suspicious pattern')}: {_money(case.get('amount_entered', 0))} entered the scheme "
                   f"and {_money(case.get('amount_at_risk', 0))} is still held away from where it entered.",
        "narrative": " ".join(part for part in [
            f"{len(trail)} transfers took place between {case.get('start_time', '')[:16].replace('T', ' ')} and "
            f"{case.get('end_time', '')[:16].replace('T', ' ')}.",
            f"Money entered from {', '.join(by_role['ORIGIN'])}." if by_role.get("ORIGIN") else "",
            f"It was collected by {', '.join(by_role['COLLECTOR'])}." if by_role.get("COLLECTOR") else "",
            f"It passed through {', '.join(by_role['INTERMEDIARY'])}." if by_role.get("INTERMEDIARY") else "",
            f"It was split out by {', '.join(by_role['DISTRIBUTOR'])}." if by_role.get("DISTRIBUTOR") else "",
            f"It stopped at {', '.join(by_role['EXIT'])}." if by_role.get("EXIT") else "",
            "The full transfer list is in the case timeline.",
        ] if part),
        "key_findings": findings,
        "recommended_action": ("Escalate: open an investigation case and review the STR draft." if high
                               else "Investigate: assign to an analyst to review the flagged transfers."),
        "confidence": "medium",
        "gaps": ["Customer due-diligence (KYC) records", "Account statements", "Customer explanation of the transfers"],
        "source": "template",
        "reason": reason,
    }


class _Unavailable(Exception):
    """The LLM could not produce an answer; the reason is shown with the template write-up."""


def _call_anthropic(case: dict[str, Any], client: Any = None) -> tuple[str, dict[str, Any]]:
    """Claude through the Anthropic SDK (paid; needs ANTHROPIC_API_KEY or `ant auth login`)."""
    try:
        import anthropic
    except ImportError as exc:
        raise _Unavailable("anthropic SDK not installed") from exc
    try:
        client = client or anthropic.Anthropic()
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(case_input(case), indent=1)}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            # Refusal fallback: if the model declines, the API re-runs the request on a fallback model.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise _Unavailable("no valid Anthropic credentials") from exc
    except anthropic.RateLimitError as exc:
        raise _Unavailable("Anthropic API rate limit reached; try again later") from exc
    except anthropic.APIConnectionError as exc:
        raise _Unavailable("Anthropic API not reachable") from exc
    except anthropic.APIStatusError as exc:
        raise _Unavailable(f"Anthropic API error {exc.status_code}") from exc
    except anthropic.AnthropicError as exc:
        raise _Unavailable(f"LLM unavailable: {type(exc).__name__}") from exc
    except TypeError as exc:
        # The SDK raises a plain TypeError when no credentials are configured at all.
        # Only that case falls back; any other TypeError is a bug and must surface.
        if "authentication method" not in str(exc):
            raise
        raise _Unavailable("no Anthropic credentials configured") from exc
    if response.stop_reason == "refusal":
        raise _Unavailable("model declined the request")
    if response.stop_reason == "max_tokens":
        raise _Unavailable("model output was cut off")
    text = next((b.text for b in response.content if b.type == "text"), "")
    usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
    return text, {"model": getattr(response, "model", MODEL), "usage": usage}


def _call_ollama(case: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """A local open model through Ollama (free, offline; case data never leaves the machine)."""
    import urllib.error
    import urllib.request

    base = os.getenv("AML_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("AML_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    num_ctx = int(os.getenv("AML_OLLAMA_NUM_CTX", "16384"))
    prompt = json.dumps(case_input(case), indent=1)
    # Ollama silently drops the start of a prompt longer than its context window,
    # which would hide part of the case from the model. Refuse instead (~3 characters per token).
    if (len(SYSTEM_PROMPT) + len(prompt)) / 3 > 0.8 * num_ctx:
        raise _Unavailable(f"case too large for the local model's {num_ctx}-token context (set AML_OLLAMA_NUM_CTX)")
    body = {
        "model": model,
        "stream": False,
        "format": OUTPUT_SCHEMA,  # Ollama structured output: the reply must match this JSON schema
        "options": {"temperature": 0, "num_ctx": num_ctx},
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
    }
    request = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            data = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise _Unavailable(f"local model {model} is not downloaded (run: ollama pull {model})") from exc
        raise _Unavailable(f"Ollama error {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise _Unavailable(f"Ollama not reachable at {base} (start the Ollama app)") from exc
    if data.get("done_reason") == "length":
        raise _Unavailable("model output was cut off")
    usage = {"input_tokens": data.get("prompt_eval_count"), "output_tokens": data.get("eval_count")}
    return data.get("message", {}).get("content", ""), {"model": data.get("model", model), "usage": usage}


def generate(case: dict[str, Any], client: Any = None, provider: str | None = None) -> dict[str, Any]:
    """Grounded narrative for one case: the LLM's when available and verified, the template otherwise.

    Provider: `provider`, else AML_LLM_PROVIDER, else "ollama" (local, free). Passing an
    Anthropic `client` selects Claude.
    """
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    provider = "anthropic" if client is not None else (provider or os.getenv("AML_LLM_PROVIDER", "ollama")).lower()
    if provider not in PROVIDERS:
        raise ValueError(f"unknown LLM provider {provider!r}; use one of {sorted(PROVIDERS)}")
    try:
        text, meta = _call_anthropic(case, client) if provider == "anthropic" else _call_ollama(case)
    except _Unavailable as exc:
        return {**template_narrative(case, str(exc)), "provider": provider, "generated_at": generated_at}
    try:
        output = json.loads(text)
    except json.JSONDecodeError:
        return {**template_narrative(case, "model returned invalid JSON"), "provider": provider, "generated_at": generated_at}
    missing = [key for key in OUTPUT_SCHEMA["required"] if key not in output]
    if missing:
        return {**template_narrative(case, f"model output missing {', '.join(missing)}"), "provider": provider, "generated_at": generated_at}

    check = verify(output, case)
    if check["unknown_ids"] or check["findings_without_evidence"]:
        rejected = template_narrative(case, "LLM narrative rejected: it referenced ids not in the case or uncited findings")
        return {**rejected, "provider": provider, "verification": check, "generated_at": generated_at}
    return {**output, "source": "llm", "provider": provider, "model": meta["model"], "verification": check,
            "generated_at": generated_at, "usage": meta["usage"]}
