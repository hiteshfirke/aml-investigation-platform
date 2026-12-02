"""Observable money-laundering typology detection for the scenario agent.

Every detector works only on data a bank would hold: account-to-account
transfers (amount, timestamp, countries, company reference) and account status.
Nothing here reads simulator labels (criminal_scenarios, scenario_entities,
ground_truth). Amount thresholds are percentiles of the simulation's own
transfer distribution, so they follow concept drift instead of matching the
generator's hard-coded ranges.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterable

HOP_WINDOW = timedelta(hours=72)        # max gap between consecutive hops of a chain or cycle
PATTERN_SPAN = timedelta(days=7)        # max duration of one chain, cycle or pass-through
BURST_WINDOW = timedelta(hours=48)      # fan-in / fan-out burst
STRUCTURING_WINDOW = timedelta(hours=72)
STRUCTURING_MIN_COUNT = 4               # repeated transfers between the same pair
FAN_MIN_COUNTERPARTIES = 4
LARGE_PERCENTILE = 0.75                 # edges eligible for graph patterns
VERY_LARGE_PERCENTILE = 0.95            # dormant-account reactivation inflow
# Share of a dormant account's inflow that must leave again. 0.5 = "most of it";
# 0.25 raised held-out recall ~93% -> ~97% but cost ~3 points of precision.
DORMANT_OUTFLOW_RATIO = 0.5
MAX_HOPS = 6
LAYERING_MIN_HOPS = 4                   # 3-hop chains of large transfers occur by chance in normal traffic
LAYERING_MAX_GAP = timedelta(hours=24)  # layering forwards funds within a day of receiving them

# When patterns overlap (a mule ring also contains a cycle and chains), the
# merged finding is named after the most specific typology present.
TYPOLOGY_PRIORITY = [
    "shell_company",
    "dormant_account_activation",
    "cross_border_chain",
    "structuring",
    "money_mule",
    "circular_transfer",
    "funnel_account",
    "layering",
    "rapid_fan_out",  # fan-out with no observed onward movement
]
BASE_SCORE = {
    "rapid_fan_out": 45,
    "shell_company": 70,
    "dormant_account_activation": 70,
    "cross_border_chain": 65,
    "structuring": 60,
    "money_mule": 70,
    "circular_transfer": 65,
    "funnel_account": 55,
    "layering": 55,
}


@dataclass(frozen=True)
class Transfer:
    transaction_id: str
    sender: str
    receiver: str
    timestamp: datetime
    amount: float
    cross_border: bool
    company_id: str | None
    sender_country: str | None = None
    receiver_country: str | None = None
    device_id: str | None = None


@dataclass
class Pattern:
    typology: str
    primary_account: str
    transfers: list[Transfer]
    signals: list[str] = field(default_factory=list)


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def to_transfers(rows: Iterable[dict[str, Any]]) -> list[Transfer]:
    transfers = []
    for row in rows:
        sender, receiver = row.get("sender_account_id"), row.get("receiver_account_id")
        timestamp = _parse_time(row.get("timestamp"))
        try:
            amount = float(row.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if not sender or not receiver or sender != sender or receiver != receiver or timestamp is None:
            continue  # `x != x` filters pandas NaN
        sender_country, receiver_country = row.get("sender_country"), row.get("receiver_country")
        company, device = row.get("company_id"), row.get("device_id")
        transfers.append(Transfer(
            transaction_id=str(row.get("transaction_id")),
            sender=str(sender),
            receiver=str(receiver),
            timestamp=timestamp,
            amount=amount,
            cross_border=bool(sender_country and receiver_country and sender_country != receiver_country),
            company_id=str(company) if company and company == company else None,
            sender_country=sender_country or None,
            receiver_country=receiver_country or None,
            device_id=str(device) if device and device == device else None,
        ))
    return sorted(transfers, key=lambda t: t.timestamp)


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return float("inf")
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def _bursts(transfers: list[Transfer], window: timedelta) -> list[list[Transfer]]:
    """Maximal groups of time-sorted transfers whose span fits in `window`."""
    groups, start = [], 0
    for end in range(len(transfers)):
        while transfers[end].timestamp - transfers[start].timestamp > window:
            start += 1
        if end == len(transfers) - 1 or transfers[end + 1].timestamp - transfers[start].timestamp > window:
            groups.append(transfers[start:end + 1])
    return groups


def detect_structuring(transfers: list[Transfer]) -> list[Pattern]:
    """Many transfers between the same two accounts in a short window."""
    by_pair: dict[tuple[str, str], list[Transfer]] = defaultdict(list)
    for t in transfers:
        by_pair[(t.sender, t.receiver)].append(t)
    patterns = []
    for (sender, _), pair_transfers in by_pair.items():
        for burst in _bursts(pair_transfers, STRUCTURING_WINDOW):
            if len(burst) >= STRUCTURING_MIN_COUNT:
                patterns.append(Pattern("structuring", sender, burst, [f"{len(burst)}_transfers_same_pair_72h"]))
    return patterns


def detect_fan_patterns(large: list[Transfer]) -> list[Pattern]:
    """Fan-in to one account (funnel) or fan-out from one account (mule source)."""
    patterns = []
    for key, typology in (("receiver", "funnel_account"), ("sender", "money_mule")):
        grouped: dict[str, list[Transfer]] = defaultdict(list)
        for t in large:
            grouped[getattr(t, key)].append(t)
        other = "sender" if key == "receiver" else "receiver"
        for account, account_transfers in grouped.items():
            for burst in _bursts(account_transfers, BURST_WINDOW):
                counterparties = {getattr(t, other) for t in burst}
                if len(counterparties) >= FAN_MIN_COUNTERPARTIES:
                    direction = "in" if key == "receiver" else "out"
                    patterns.append(Pattern(typology, account, burst, [f"fan_{direction}_{len(counterparties)}_accounts_48h"]))
    # A fan-out is only a mule pattern if the recipients move the money on; that
    # check happens when it merges with an onward chain (see _merge).
    return patterns


def _time_ordered_paths(large: list[Transfer]) -> Iterable[list[Transfer]]:
    """Paths of >= 2 hops where each hop follows the previous within HOP_WINDOW."""
    outgoing: dict[str, list[Transfer]] = defaultdict(list)
    for t in large:
        outgoing[t.sender].append(t)

    def extend(path: list[Transfer]):
        last = path[-1]
        visited = {path[0].sender} | {t.receiver for t in path[:-1]}
        extended = False
        if len(path) < MAX_HOPS:
            for nxt in outgoing.get(last.receiver, []):
                if not (last.timestamp <= nxt.timestamp <= last.timestamp + HOP_WINDOW):
                    continue
                if nxt.timestamp - path[0].timestamp > PATTERN_SPAN:
                    continue
                if nxt.receiver in visited and nxt.receiver != path[0].sender:
                    continue
                extended = True
                if nxt.receiver == path[0].sender:
                    yield path + [nxt]  # closed cycle; stop extending it
                else:
                    yield from extend(path + [nxt])
        if not extended and len(path) >= 2:
            yield path

    for start in large:
        yield from extend([start])


def _jurisdiction_route(path: list[Transfer]) -> list[str] | None:
    """Countries the funds pass through, if each hop leaves from where the last one landed."""
    route = [path[0].sender_country]
    for prev, nxt in zip(path, path[1:]):
        if not prev.receiver_country or prev.receiver_country != nxt.sender_country:
            return None
        route.append(prev.receiver_country)
    route.append(path[-1].receiver_country)
    return route if all(route) else None


def detect_paths(large: list[Transfer]) -> list[Pattern]:
    """Cycles (funds return to origin), cross-border chains and layering chains."""
    patterns, seen = [], set()
    for path in _time_ordered_paths(large):
        key = frozenset(t.transaction_id for t in path)
        if key in seen:
            continue
        seen.add(key)
        hops = len(path)
        is_cycle = path[-1].receiver == path[0].sender
        route = _jurisdiction_route(path)
        jurisdictions = len(set(route)) if route else 0
        if is_cycle and hops >= 3:
            patterns.append(Pattern("circular_transfer", path[0].sender, path, [f"funds_returned_to_origin_after_{hops}_hops"]))
        elif not is_cycle and hops >= 3 and jurisdictions >= 3:
            patterns.append(Pattern("cross_border_chain", path[0].sender, path,
                                    [f"continuous_route_through_{jurisdictions}_jurisdictions"]))
        elif not is_cycle and hops >= LAYERING_MIN_HOPS and all(
            b.timestamp - a.timestamp <= LAYERING_MAX_GAP for a, b in zip(path, path[1:])
        ):
            patterns.append(Pattern("layering", path[0].sender, path, [f"{hops}_hop_rapid_chain"]))
    return patterns


def detect_pass_through(large: list[Transfer], very_large: float, dormant: set[str]) -> list[Pattern]:
    """Funds that enter and leave one account quickly.

    - shell_company: >= 2 large inflows and >= 2 large outflows within the span,
      all referencing the same company.
    - dormant_account_activation: a dormant account receives a very large inflow
      and sends at least half of it back out within the span.
    """
    by_account: dict[str, list[tuple[str, Transfer]]] = defaultdict(list)
    for t in large:
        by_account[t.receiver].append(("in", t))
        by_account[t.sender].append(("out", t))
    patterns = []
    for account, flows in by_account.items():
        flows.sort(key=lambda item: item[1].timestamp)
        for index, (direction, first) in enumerate(flows):
            if direction != "in":
                continue
            window = [(d, t) for d, t in flows[index:] if t.timestamp - first.timestamp <= PATTERN_SPAN]
            inflows = [t for d, t in window if d == "in"]
            outflows = [t for d, t in window if d == "out"]
            if not outflows:
                continue
            if first.company_id:
                company_in = [t for t in inflows if t.company_id == first.company_id]
                company_out = [t for t in outflows if t.company_id == first.company_id]
                if len(company_in) >= 2 and len(company_out) >= 2:
                    patterns.append(Pattern("shell_company", account, company_in + company_out,
                                            [f"pass_through_{len(company_in)}_in_{len(company_out)}_out", "single_company_reference"]))
            if account in dormant and first.amount >= very_large:
                # Keep only the outflows that carry the money out (largest first), not
                # every ordinary payment the account makes in the same week.
                carried, taken = [], 0.0
                for t in sorted(outflows, key=lambda t: t.amount, reverse=True):
                    if taken >= DORMANT_OUTFLOW_RATIO * first.amount:
                        break
                    carried.append(t)
                    taken += t.amount
                if taken >= DORMANT_OUTFLOW_RATIO * first.amount:
                    patterns.append(Pattern("dormant_account_activation", account, [first] + carried,
                                            ["dormant_account_large_inflow", "rapid_outflow"]))
    return patterns


def _merge(patterns: list[Pattern]) -> list[Pattern]:
    """Merge patterns that share a transaction into one finding."""
    parent = list(range(len(patterns)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[str, int] = {}
    for i, pattern in enumerate(patterns):
        for t in pattern.transfers:
            if t.transaction_id in owner:
                parent[find(i)] = find(owner[t.transaction_id])
            else:
                owner[t.transaction_id] = i

    groups: dict[int, list[Pattern]] = defaultdict(list)
    for i, pattern in enumerate(patterns):
        groups[find(i)].append(pattern)

    merged = []
    for members in groups.values():
        typologies = {p.typology for p in members}
        # A fan-out only means "mule" when the money then moves on (a chain or cycle).
        if typologies == {"money_mule"}:
            typologies = {"rapid_fan_out"}
        if "money_mule" in typologies and typologies & {"circular_transfer", "layering", "cross_border_chain"}:
            typologies.discard("circular_transfer")
            typologies.discard("layering")
        typology = min(typologies, key=TYPOLOGY_PRIORITY.index)
        lead = next((p for p in members if p.typology == typology), members[0])
        transfers = {t.transaction_id: t for p in members for t in p.transfers}
        signals = sorted({s for p in members for s in p.signals})
        merged.append(Pattern(typology, lead.primary_account, sorted(transfers.values(), key=lambda t: t.timestamp), signals))
    return merged


def detect_typologies(transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]]) -> list[Pattern]:
    transfers = to_transfers(transactions)
    amounts = [t.amount for t in transfers]
    large_threshold = _percentile(amounts, LARGE_PERCENTILE)
    very_large = _percentile(amounts, VERY_LARGE_PERCENTILE)
    large = [t for t in transfers if t.amount >= large_threshold]
    dormant = {str(a.get("account_id")) for a in accounts if str(a.get("status", "")).upper() == "DORMANT"}

    patterns = detect_structuring(transfers)
    patterns += detect_fan_patterns(large)
    patterns += detect_paths(large)
    patterns += detect_pass_through(large, very_large, dormant)
    return _merge(patterns)
