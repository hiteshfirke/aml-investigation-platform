# LLM Investigator

> **Current workflow:** the live worker persists alert investigations in `live.investigations`; the narrative endpoints and Money Trail/STR workflow are described below. The older batch simulator does not invoke the live worker. Live API routes and case behavior are documented in [`backend/API_CONTRACT.md`](../backend/API_CONTRACT.md).

Synopsis objective 6: "generate explainable investigation reports using Large Language Models (LLMs) that summarize suspicious activities and recommend investigator actions". Architecture: "LLM Investigator (case summary, reasoning, investigation report, recommended action)".

Code: `backend/agents/llm_investigator.py`, `generate_narrative` / `get_narrative` in `backend/services/investigation_service.py`. UI: "Investigator narrative" panel on the Money Trail page.

## How it works

1. **Input:** one investigation case (money trail, account roles, amounts received/sent/held, origins, amount at risk, signals, typology). Nothing else is sent.
2. **Model call**, with the same system prompt and JSON schema for every provider:
   - system prompt: use only the case's facts, copy ids and amounts exactly, cite evidence for every finding, say "consistent with" rather than asserting a crime, list missing information as gaps;
   - **structured output** (JSON schema): `summary`, `narrative`, `key_findings[{statement, evidence[]}]`, `recommended_action`, `confidence`, `gaps[]`.

   | Provider | Model | Cost | Where the data goes | Selected by |
   |---|---|---|---|---|
   | **`ollama` (default)** | `qwen2.5:14b`, open-weight, run locally by [Ollama](https://ollama.com) | Free | Stays on the machine; works offline | default |
   | `anthropic` | Claude `claude-opus-5-5` (effort `medium`), with server-side refusal fallback | Paid per token | Anthropic API | `AML_LLM_PROVIDER=anthropic` |

   The Ollama call uses only Python's standard library, requests the JSON schema through Ollama's `format`, sets temperature 0, and sets a 16k-token context. A case too large for that context is refused rather than silently cut off.
3. **Verification against the case data (every response):**
   - every account / transaction / company / device id in the text and the evidence lists must exist in the case. If one does not, **the narrative is rejected** and the template is used;
   - every finding must cite evidence, otherwise it is rejected;
   - every amount written as "INR …" must match an amount in the case (within INR 1 or 0.5%). If not, it is **flagged** for the analyst, not hidden.
4. **Fallback:** when the model is not available (Ollama not running or model not downloaded, no Claude credentials), on an error, refusal, truncated or invalid output, or a rejected narrative, a deterministic template write-up from the case data is returned, marked `source: "template"` with the reason.
5. **Saving:** each narrative is stored in `live.investigations` (one row per alert, `INV_<alert_id>`); the live worker's investigator writes the same row, and the latest one is served.
6. **STR draft:** when a verified LLM narrative exists, it becomes the "Grounds of suspicion" section of the STR draft, with a note saying it was drafted by the LLM Investigator and how it was checked.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/investigation-cases/{case_id}/narrative` | Saved narrative (404 if none); `case_id` is the alert id |
| `POST` | `/api/investigation-cases/{case_id}/narrative` | Generate (calls the configured LLM: local Ollama by default) |

## Configuration

**Local (default, free):** install [Ollama](https://ollama.com), start it, and download the model once:

```bash
ollama pull qwen2.5:14b
```

| Variable | Default | Purpose |
|---|---|---|
| `AML_LLM_PROVIDER` | `ollama` | `ollama` or `anthropic` |
| `AML_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server |
| `AML_OLLAMA_MODEL` | `qwen2.5:14b` | any Ollama model that supports structured output |
| `AML_OLLAMA_NUM_CTX` | `16384` | context window in tokens |

**Claude (optional, paid):** set `AML_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` (or `ant auth login`). Each generation is one API request: a few thousand input tokens and up to 8,000 output tokens.

## Data

With the default local model, case data never leaves the machine. With the `anthropic` provider it is sent to the Anthropic API; in this project all data is synthetic, but with real customer data the bank's data-sharing and retention requirements apply.

## Tests

`tests/test_llm_investigator.py` uses a fake Anthropic client and a stub Ollama server (tests never call a real model) and covers: Ollama as the default provider and its request (schema, temperature 0, case data only in the user message), Ollama failures (not running, model not downloaded, output cut off, case too large), unknown provider, and for Claude: the exact request (model, schema, fallback, case data only in the user message), acceptance of a grounded narrative, rejection of an invented id or an uncited finding, flagging of an unknown amount, refusal and truncation, missing credentials, that unrelated errors are not swallowed, the endpoints, the STR integration and stale-narrative detection.

## Live results (local model)

`qwen2.5:14b` on an Apple M1 Max (32 GB), simulation SIM_66e0b62ba6, the six highest-risk cases (shell company, dormant reactivation, money mule):

| Measure | Result |
|---|---|
| Narratives accepted by verification | 6 / 6 |
| Invented ids | 0 |
| Amounts not matching the data | 0 |
| Time per narrative | 56-73 s (≈ 3,000 input / 650-850 output tokens) |
| Recommended action | "Escalate…" naming the accounts, for all six (risk scores 90+) |

A manual read of the first narrative found three problems the id/amount check cannot catch: it said the collector account was "held by" a company (the data only shows the transfers reference one), it recommended only "further investigation" for a 95/100 case, and it did not name the accounts. Three prompt rules fixed all three (name accounts by id, never infer ownership, base the action on the risk score); the rerun passed verification with 22 ids checked.

## Limitations

- The Claude provider has not been run against the live API in this project (no credentials); its request shape was checked against the installed SDK (anthropic 2.16).
- A 14B local model is weaker than Claude; the verification step is what keeps its mistakes from reaching the analyst.
- Verification checks ids and amounts, not the reasoning; an analyst still reviews the text before it is used.
- Amounts the model computes (for example a sum it states) are flagged when they do not appear in the case data, even if correct.
