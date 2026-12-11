# Decision Agent

> **Scope:** this page documents offline batch fusion and its evaluation only. Live scoring uses separate weights in `models/live_decision_weights.json`, including the OpenSanctions exposure input, and separate live thresholds; see [SYNOPSIS_STATUS.md](SYNOPSIS_STATUS.md) and `GET /api/live/scorecard`. Batch PR-AUC and thresholds below are not live-stream results.

Synopsis objective 7: "combine evidence from all AI agents using a Decision Agent that produces an overall risk score and investigation recommendation". Architecture: Evidence Fusion Engine (weighted aggregation) and Decision Agent (final risk score, level Low / Medium / High).

Code: `backend/agents/decision.py`. Weights: `models/decision_weights.json` (plain JSON numbers; applied without any ML library).

## Method

1. **Evidence per account.** Every agent's findings are mapped to accounts:
   - ML Transaction Agent: a flagged transfer counts for its sender **and** receiver (probability).
   - Scenario Agent: a typology finding counts for **every** account in the scheme (risk score / 100).
   - Anomaly, Behavior, Similarity agents: their account findings (risk score / 100).
   - Graph and OSINT findings are kept as evidence but not in the learned score: the Graph Agent needs Neo4j and OSINT scores companies and beneficiaries, so neither can be trained from the simulation files.
2. **Weighted fusion.** Logistic regression over six signals (the five agents plus the number of agents that agree) gives a risk probability. The weights are learned on **5 fusion simulations that the ML Transaction Agent never saw**; training on the ML agent's own training data would make it look perfect and be over-trusted.
3. **Levels.** Thresholds are set on a validation simulation:
   - **High:** accounts above it are at least 90% fraud.
   - **Medium:** the band below High is at least 20% fraud. The fused probability is sharply bimodal, and no band below High reaches 50%, so Medium means "worth an analyst's look", not "probably fraud".
   - **Low:** everything else.
4. **Output per account:** risk score (0-100), probability, level, recommended action, typologies involved, contributing agents, and each signal's contribution (weight × value).

| Level | Recommended action |
|---|---|
| High | Escalate: open an investigation case now, review the money trail and STR draft, consider holding outgoing transfers pending review |
| Medium | Investigate: assign to an analyst to review the flagged transfers and counterparties |
| Low | Monitor: no action now, keep under enhanced monitoring |

## Learned weights

| Signal | Weight |
|---|---|
| Scenario (typology rules) | +4.80 |
| ML Transaction Agent | +4.32 |
| Anomaly Agent | +1.03 |
| Corroborating agents (count) | +0.75 |
| Behavior Agent | −2.16 |
| Similarity Agent | −2.45 |
| Intercept | −6.00 |

Behavior and Similarity get negative weights: on their own they mostly flag legitimate high-volume accounts, so a flag from them alone points to a false positive.

## Results

Five held-out simulations (seeds 101, 202, 303, 404, 505), none used to train the ML agent or the fusion weights. Account level, about 191 fraud accounts per simulation; fraud accounts no agent flagged count as missed.

| Method | PR-AUC |
|---|---|
| **Decision Agent (learned fusion)** | **0.979** |
| Strongest single agent signal | 0.949 |
| Number of agents that flagged the account | 0.821 |
| Previous combiner (max score + 15 per extra agent) | 0.42 |

| Level | Accounts per simulation | Precision |
|---|---|---|
| High | 194 | 0.933 |
| Medium | 0 | — |
| High + Medium recall | | 0.939 |

With the current generator (customers own their devices; sharing only within households) no score band below High reached Medium's 0.2 precision target on the validation simulation, so the Medium band is empty and every account below High is Low. On the previous generator High was 0.865 precise, Medium 0.172, and High + Medium recall 0.973.

### Which signals matter (leave one out, PR-AUC; previous generator)

| Signal removed | PR-AUC |
|---|---|
| none | 0.979 |
| ML Transaction Agent | 0.976 |
| Scenario Agent | 0.976 |
| Anomaly / Behavior / Similarity | 0.979 |
| Corroborating count | 0.980 |

The ML agent and the typology rules overlap heavily on this simulator: either one alone carries most of the fusion. The other agents add nothing measurable here. Their weights are kept because they are learned, and so that a different population or new patterns can show their value.

## Reproduce

```bash
python -m backend.agents.decision train outputs/SIM_<fusion1> ... outputs/SIM_<fusion5>
python -m backend.agents.decision evaluate outputs/SIM_<held-out> ...
```

`train` refuses simulations the ML Transaction Agent was trained on; `evaluate` refuses any simulation used for training.

## Limitations

- High precision on held-out data is 0.933 (target 0.9). The Medium band is empty on the current generator (see above).
- Graph and OSINT evidence are shown but not scored.
- Weights are specific to this simulator's agents and populations; retrain them if an agent changes.
