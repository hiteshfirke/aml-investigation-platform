# Anomaly Detection Agent

> **Scope:** this page records the offline batch-simulator design and held-out results. The live worker uses a rolling `RollingDetector` reference (`models/live_anomaly_reference.json`) and scores accounts touched in each cycle; it is evaluated separately through `/api/live/scorecard` and `python -m live.warmup`. Do not read the batch figures below as live-stream metrics. See [SYNOPSIS_STATUS.md](SYNOPSIS_STATUS.md) for the live system map.

Synopsis architecture: "Anomaly Detection Agent: Isolation Forest, Autoencoder, One-Class SVM".

Code: `backend/agents/anomaly.py`, `anomaly_agent` in `backend/agents/scoring.py`.

## Method

- **Unit:** account. **Unsupervised:** each detector is fitted on the simulation's own accounts and scores how far each account is from the population. No labels are used for fitting or tuning; they are used only by `evaluate`.
- **Detectors:** Isolation Forest (300 trees), One-Class SVM (RBF kernel, nu = 0.05), Autoencoder (scikit-learn MLP 11-8-3-8-11 trained to reconstruct standardised features; score = reconstruction error).
- **Ensemble:** mean percentile rank of Isolation Forest and One-Class SVM. The autoencoder is still computed and reported for every account, but on development simulations every ensemble that included it scored lower, so it is not part of the ensemble.
- **Alerts:** the top 5% of accounts by ensemble score (an analyst review budget). Each alert lists the three features with the largest deviation (z-score).

## Features: peak behaviour, not monthly totals

A laundering scheme is a short burst on top of an account's ordinary activity, so monthly totals bury it. A first version with totals and counts reached PR-AUC 0.25 on the development simulations; peak features raised Isolation Forest to 0.29 and its precision at the 5% budget from 0.35 to 0.47.

| Feature | Meaning |
|---|---|
| `log_largest_transfer`, `largest_vs_typical` | biggest transfer, absolute and relative to the account's median |
| `log_peak_out_72h`, `log_peak_in_72h` | most money sent / received in any 72-hour window |
| `peak_forwarded_share`, `fastest_forward_hours` | how much of a large inflow was sent on within 72 h, and how quickly |
| `max_fan_in_48h`, `max_fan_out_48h` | most distinct senders / receivers in any 48-hour window |
| `max_pair_repeats_72h` | most transfers to the same receiver in 72 h |
| `cross_border_share`, `dormant` | share of cross-border transfers, account status |

Generator artifacts (beneficiary or company present, transaction type, channel, IP, time of day) are excluded, as for the ML Transaction Agent.

## Results

Design choices (features, ensemble) were made on the 8 development (training) simulations. Reported numbers are from the 5 untouched held-out simulations (seeds 101, 202, 303, 404, 505). About 15% of accounts take part in an injected scenario (the base rate).

| Detector | PR-AUC | Precision @ 5% | Recall @ 5% |
|---|---|---|---|
| Isolation Forest | 0.284 | 0.489 | 0.167 |
| One-Class SVM | 0.282 | 0.434 | 0.148 |
| Autoencoder | 0.245 | 0.317 | 0.108 |
| **Ensemble (IF + OCSVM)** | **0.289** | **0.459** | 0.156 |

At a 15% budget the ensemble reaches precision 0.32 and recall 0.32.

For reference, FraudGraph's unsupervised layer (re-implemented from their report) scored precision 0.47 at the same 5% budget on an earlier held-out set of five simulations from the same seeds (some at different difficulty levels), so the two are comparable in kind but not run on identical data.

### What it adds to the other agents

On the held-out simulations, the typology rules find 96% of fraud accounts and the ML Transaction Agent 95%. The Anomaly Agent finds 16%, and only **1** fraud account that neither of the others found. In this simulator every injected pattern is already known to the rules and present in the ML training data, so a label-free detector has little left to find.

Its role is therefore:

1. A safety net for patterns nobody has written a rule for or trained a model on.
2. Independent, label-free corroboration: when it flags an account that a supervised agent also flags, the Decision Agent can raise confidence.

## Reproduce

```bash
python -m backend.agents.anomaly evaluate outputs/SIM_<id> ... [--budget 0.05]
```

## Limitations

- Modest detection on its own (PR-AUC 0.29); it is not a replacement for the supervised and typology agents.
- Scores are relative to one simulation's population; a different population changes what counts as unusual.
- Not tested on patterns outside the simulator's eight typologies, which is where its value should show. That needs a scenario type the other agents do not know.
