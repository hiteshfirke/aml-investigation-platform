"""Investigation layer: turn detected patterns into laundering cases.

Detection answers "which accounts are suspicious". This module answers the
investigator's questions about a detected pattern:

- Where did the money enter, where is it now, and how much reached each place?
  (`trace_funds`: proportional attribution along the time-ordered trail)
- What part did each account play? (`assign_roles`)
- Which case accounts were operated from the same device? (`build_cases`)
- Which case should be investigated first? (amount still at risk)

Like the detectors, it reads only observable data: transfers and accounts.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

from backend.agents.typologies import BASE_SCORE, Transfer, detect_typologies

ORIGIN = "ORIGIN"              # funds enter the scheme here (placement)
INTERMEDIARY = "INTERMEDIARY"  # receives and passes funds on (layering, mules)
COLLECTOR = "COLLECTOR"        # aggregation point receiving from >= 3 accounts
DISTRIBUTOR = "DISTRIBUTOR"    # splits funds to >= 3 accounts without being the origin
EXIT = "EXIT"                  # funds stop here (integration / cash-out point)

FAN_COUNTERPARTIES = 3
HOLDING_SHARE = 0.10           # an account "holds" proceeds if it keeps >= 10% of the scheme's funds


def assign_roles(transfers: list[Transfer]) -> dict[str, str]:
    """Role of each account from its position in the money flow of one case."""
    flows: dict[str, list[tuple[str, Transfer]]] = defaultdict(list)
    for t in transfers:
        flows[t.sender].append(("out", t))
        flows[t.receiver].append(("in", t))
    roles = {}
    for account, events in flows.items():
        events.sort(key=lambda item: item[1].timestamp)
        amount_in = sum(t.amount for d, t in events if d == "in")
        amount_out = sum(t.amount for d, t in events if d == "out")
        senders = {t.sender for d, t in events if d == "in"}
        receivers = {t.receiver for d, t in events if d == "out"}
        first, last = events[0][0], events[-1][0]
        if len(senders) >= FAN_COUNTERPARTIES:
            roles[account] = COLLECTOR
        elif first == "out" and amount_out >= amount_in:
            roles[account] = ORIGIN
        elif last == "in" and amount_in >= amount_out:
            roles[account] = EXIT
        elif len(receivers) >= FAN_COUNTERPARTIES:
            roles[account] = DISTRIBUTOR
        else:
            roles[account] = INTERMEDIARY
    return roles


@dataclass
class FundTrace:
    entered: dict[str, float]                 # origin account -> amount it put into the scheme
    holdings: dict[str, dict[str, float]]     # account -> {origin: amount still held at the end}

    @property
    def total_entered(self) -> float:
        return sum(self.entered.values())

    def held(self, account: str) -> float:
        return sum(self.holdings.get(account, {}).values())


def trace_funds(transfers: list[Transfer]) -> FundTrace:
    """Follow the scheme's money with proportional (pro-rata) attribution.

    Transfers are replayed in time order. Each account keeps a pool of scheme
    funds labelled by origin. When it sends, the payment draws from that pool in
    proportion to its mix; any part of the payment larger than the pool is new
    money that the sender itself puts into the scheme.
    """
    pools: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    entered: dict[str, float] = defaultdict(float)
    for t in sorted(transfers, key=lambda t: t.timestamp):
        pool = pools[t.sender]
        available = sum(pool.values())
        drawn = min(t.amount, available)
        payment: dict[str, float] = defaultdict(float)
        if drawn > 0:
            for origin, amount in list(pool.items()):
                share = amount / available * drawn
                pool[origin] -= share
                payment[origin] += share
        fresh = t.amount - drawn
        if fresh > 0:
            entered[t.sender] += fresh
            payment[t.sender] += fresh
        for origin, amount in payment.items():
            pools[t.receiver][origin] += amount
    holdings = {
        account: {o: round(a, 2) for o, a in pool.items() if a > 0.01}
        for account, pool in pools.items()
    }
    return FundTrace(
        entered={o: round(a, 2) for o, a in entered.items()},
        holdings={a: h for a, h in holdings.items() if h},
    )


@dataclass
class Case:
    case_id: str
    typology: str
    signals: list[str]
    transfers: list[Transfer]
    roles: dict[str, str]
    trace: FundTrace
    companies: list[str]
    # device -> case accounts that sent case transfers from it. Reported as a fact only:
    # pulling in *outside* accounts on the same device was evaluated and scored below
    # the random base rate (0.09 vs 0.15 on held-out runs), so it is not done.
    shared_devices: dict[str, list[str]] = field(default_factory=dict)

    @property
    def amount_at_risk(self) -> float:
        """Scheme funds sitting in accounts other than where they entered."""
        return round(sum(
            amount for account, held in self.trace.holdings.items()
            for origin, amount in held.items() if origin != account
        ), 2)

    @property
    def holders(self) -> list[str]:
        """Accounts holding at least HOLDING_SHARE of the scheme's funds at the end."""
        total = self.trace.total_entered
        return sorted(a for a in self.trace.holdings if total and self.trace.held(a) >= HOLDING_SHARE * total)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "typology": self.typology,
            "signals": self.signals,
            "risk_score": min(100, BASE_SCORE.get(self.typology, 50) + min(25, 3 * len(self.transfers))),
            "amount_entered": round(self.trace.total_entered, 2),
            "amount_at_risk": self.amount_at_risk,
            "roles": self.roles,
            "origins": self.trace.entered,
            "holdings": {a: round(self.trace.held(a), 2) for a in self.trace.holdings},
            "holders": self.holders,
            "companies": self.companies,
            "shared_devices": self.shared_devices,
            "start_time": self.transfers[0].timestamp.isoformat(),
            "end_time": self.transfers[-1].timestamp.isoformat(),
            "trail": [
                {
                    "transaction_id": t.transaction_id,
                    "timestamp": t.timestamp.isoformat(),
                    "sender": t.sender,
                    "receiver": t.receiver,
                    "amount": t.amount,
                    "sender_country": t.sender_country,
                    "receiver_country": t.receiver_country,
                }
                for t in self.transfers
            ],
        }


def _shared_devices(case_transfers: list[Transfer]) -> dict[str, list[str]]:
    """Devices from which two or more case accounts sent case transfers."""
    device_users: dict[str, set[str]] = defaultdict(set)
    for t in case_transfers:
        if t.device_id:
            device_users[t.device_id].add(t.sender)
    return {d: sorted(users) for d, users in device_users.items() if len(users) >= 2}


def build_cases(transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]]) -> list[Case]:
    """Detect patterns, then reconstruct each one as an investigation case.

    Cases are ordered by money at risk and numbered in that order, so CASE_0001
    is always the case to look at first.
    """
    cases = []
    for pattern in detect_typologies(transactions, accounts):
        cases.append(Case(
            case_id="",
            typology=pattern.typology,
            signals=pattern.signals,
            transfers=pattern.transfers,
            roles=assign_roles(pattern.transfers),
            trace=trace_funds(pattern.transfers),
            companies=sorted({t.company_id for t in pattern.transfers if t.company_id}),
            shared_devices=_shared_devices(pattern.transfers),
        ))
    cases.sort(key=lambda c: (-c.amount_at_risk, c.transfers[0].timestamp))
    for index, case in enumerate(cases, start=1):
        case.case_id = f"CASE_{index:04d}"
    return cases
