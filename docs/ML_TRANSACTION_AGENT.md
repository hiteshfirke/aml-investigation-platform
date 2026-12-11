# ML Transaction Agent

> **Scope:** this page records the offline batch model, its features, and held-out results. Live scoring loads the separately trained `models/live_transaction_model.json`; its quality is reported by `/api/live/scorecard` and `python -m live.warmup`. Batch performance below must not be presented as live-stream performance. See [SYNOPSIS_STATUS.md](SYNOPSIS_STATUS.md) for the two paths.

Synopsis objective 2: "a Transaction Agent for detecting suspicious financial transactions using machine learning models" (architecture diagram: Random Forest, XGBoost).

Code: `backend/agents/transaction_model.py` (features, training, evaluation), `ml_transaction_agent` in `backend/agents/scoring.py`. Model: `models/transaction_model.json` (XGBoost JSON, no pickle) and `models/transaction_model.meta.json`.

## Method

- **Unit:** every account-to-account transfer (all injected laundering transfers are of this kind).
- **Label:** suspicious if `ground_truth.csv` lists the transaction. Labels are read only from *training* simulations; scoring never reads them.
- **Model:** XGBoost, 300 trees, depth 5, class imbalance handled with `scale_pos_weight`. Random Forest trained the same way for comparison.
- **Alert threshold:** fitted on all but the last training simulation, threshold chosen for best F1 on that last one, then the model is refitted on all training simulations.
- **Explanations:** each alert lists the three features that raised its score most, from XGBoost's per-prediction feature contributions.

## Features (no look-ahead)

Each feature uses only information available at the moment of the transfer.

| Feature | Meaning |
|---|---|
| `log_amount`, `amount_percentile` | size of the transfer, absolute and relative to the simulation's transfers |
| `amount_vs_sender_median` | size relative to what the sender usually sends |
| `cross_border` | sender and receiver countries differ |
| `sender_out_72h`, `sender_receivers_72h` | how many transfers / distinct receivers the sender had in 72 h |
| `sender_in_72h`, `pass_through_ratio` | money received in the previous 72 h, and its size relative to this transfer |
| `pair_repeats_72h` | repeated transfers between the same two accounts in 72 h |
| `receiver_senders_48h` | distinct accounts paying the receiver in 48 h |
| `hours_since_sender_active` | velocity |
| `sender_devices_7d` | distinct devices used by the sender in 7 days |
| `sender_dormant`, `receiver_dormant` | account status |

### Deliberately excluded

These fields separate injected from normal transfers in this simulator because of how the generator works, not because of how laundering behaves:

| Field | Why it is excluded |
|---|---|
| beneficiary present | injected transfers never carry one; 70% of normal transfers do |
| company reference present | only injected account-to-account transfers carry one |
| transaction type, channel | injected transfers use a fixed subset |
| IP address / IP country | injected transfers pick a random IP, normal ones match the sender's country |
| time of day, exact minute/second | injected scenarios start at fixed clock hours, on the hour |

A model trained on those four artifact fields **alone** reaches PR-AUC 0.91, so including them would inflate results without learning anything about laundering.

## Results

Trained on 8 simulations (seeds 1-8, all difficulty levels), evaluated on 5 unseen simulations (seeds 101, 202, 303, 404, 505). Mean ± std over the 5 test simulations. The XGBoost row is from the current generator, where each customer owns 1-3 devices and devices are shared only within households during high/medium device-sharing drift periods; the other rows, the typology recall and the ablation below were measured on the previous generator (one random device pool), where the XGBoost model scored 0.93 / 0.91 / 0.92 / 0.98.

| Method | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|
| **ML Transaction Agent (XGBoost)** | 0.92 ± 0.02 | 0.91 ± 0.02 | **0.91 ± 0.01** | 0.97 |
| Random Forest (same features) | 0.90 ± 0.01 | 0.93 ± 0.02 | 0.91 ± 0.01 | 0.97 |
| Typology rules (scenario agent) | 0.85 ± 0.03 | 0.97 ± 0.01 | 0.91 ± 0.02 | — |
| Previous rule Transaction Agent | 0.17 ± 0.02 | 0.36 ± 0.07 | 0.23 ± 0.01 | — |

Recall by typology (all 5 test simulations):

| Typology | XGBoost | Typology rules | Previous rules |
|---|---|---|---|
| Circular transfer | 95% | 100% | 74% |
| Cross-border chain | 53% | 88% | 97% |
| Dormant reactivation | 100% | 74% | 98% |
| Funnel account | 83% | 96% | 24% |
| Layering | 95% | 92% | 86% |
| Money mule | 91% | 100% | 22% |
| Shell company | 99% | 100% | 77% |

The ML agent and the typology rules are complementary: ML is stronger on dormant reactivation, the rules on cross-border chains and mule rings.

### Ablation (PR-AUC on the test simulations)

| Features | PR-AUC |
|---|---|
| All agent features | 0.977 |
| Without `cross_border` | 0.873 |
| Behaviour and graph features only (no amount features) | 0.715 |
| Amount only | 0.324 |
| Excluded generator artifacts only (not used) | 0.910 |

## Reproduce

```bash
python -m backend.agents.transaction_model train outputs/SIM_<train1> ... outputs/SIM_<train8>
python -m backend.agents.transaction_model evaluate outputs/SIM_<test1> ... outputs/SIM_<test5>
```

`evaluate` refuses simulations that were used for training.

## Limitations

- Trained and tested on synthetic data from one simulator; performance on real bank data is unknown.
- Cross-border chains are the weak typology (53% recall).
- The agent scores single transfers; it does not reconstruct cases (the investigation layer does).
