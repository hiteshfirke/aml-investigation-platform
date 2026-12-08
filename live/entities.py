"""Real-world entities (OpenSanctions, ICIJ Offshore Leaks) and the OSINT name index."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

SCHEMAS = {"Person": "person", "Organization": "organisation", "Company": "company", "LegalEntity": "legal_entity"}
_SUFFIXES = {"ltd", "limited", "inc", "corp", "corporation", "llc", "sa", "plc", "co", "company", "pvt", "private"}
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_CHUNK = 500_000


def normalise_name(name: str) -> str:
    toks = _PUNCT.sub(" ", str(name).casefold()).split()
    while len(toks) > 1 and toks[-1] in _SUFFIXES:
        toks.pop()
    return " ".join(toks)


def _read_sanctions(csv: Path) -> pd.DataFrame:
    df = pd.read_csv(csv, usecols=["id", "schema", "name", "aliases", "countries"], dtype=str, keep_default_na=False)
    return df[df["schema"].isin(SCHEMAS) & (df["name"] != "")]


def load_sanctions(csv: Path, limit: int, prefer_country: str = "in") -> list[dict]:
    df = _read_sanctions(csv)
    codes = df["countries"].str.lower().str.split(";")
    df = df.assign(_pref=~codes.map(lambda c: prefer_country.lower() in c)).sort_values("_pref", kind="stable")
    return [{"entity_id": r.id, "name": r.name, "kind": SCHEMAS[r.schema],
             "countries": [c for c in r.countries.lower().split(";") if c],
             "source": "opensanctions", "sanctioned": True}
            for r in df.head(limit).itertuples()]


def _names(path: Path) -> dict[int, str]:
    df = pd.read_csv(path, usecols=["node_id", "name"], dtype={"node_id": "int64", "name": str})
    return dict(zip(df["node_id"], df["name"].fillna("")))


def load_offshore(icij_dir: Path, limit: int, seed: int = 0) -> list[dict]:
    ents = pd.read_csv(icij_dir / "nodes-entities.csv",
                       usecols=["node_id", "name", "jurisdiction_description", "countries"],
                       dtype={"node_id": "int64", "countries": str}).dropna(subset=["name"])
    india = ents["countries"].fillna("").str.contains("India")
    # candidate pool: all India-linked + a seeded sample of the rest (relationships decide who has officers)
    pool = pd.concat([ents[india], ents[~india].sample(min(int((~india).sum()), limit * 5), random_state=seed)])
    pool_ids = set(pool["node_id"])
    officer_of: dict[int, list[int]] = defaultdict(list)
    interm_of: dict[int, int] = {}
    for ch in pd.read_csv(icij_dir / "relationships.csv", usecols=["node_id_start", "node_id_end", "rel_type"],
                          dtype={"node_id_start": "int64", "node_id_end": "int64"}, chunksize=_CHUNK):
        ch = ch[ch["rel_type"].isin(["officer_of", "intermediary_of"]) & ch["node_id_end"].isin(pool_ids)]
        for s, e, t in zip(ch["node_id_start"], ch["node_id_end"], ch["rel_type"]):
            if t == "officer_of":
                officer_of[e].append(s)
            else:
                interm_of.setdefault(e, s)
    pool = pool[pool["node_id"].isin(officer_of)]
    pool = pd.concat([pool[india.reindex(pool.index)], pool[~india.reindex(pool.index)]]).head(limit)
    officers, interms = _names(icij_dir / "nodes-officers.csv"), _names(icij_dir / "nodes-intermediaries.csv")
    return [{"entity_id": str(r.node_id), "name": r.name, "jurisdiction": r.jurisdiction_description,
             "source": "icij",
             "officers": list(dict.fromkeys(officers[o] for o in officer_of[r.node_id] if officers.get(o))),
             "intermediary": interms.get(interm_of.get(r.node_id)) or None}
            for r in pool.itertuples()]


@dataclass(frozen=True)
class Hit:
    source: str
    entity_id: str
    matched_name: str


class NameIndex:
    def __init__(self) -> None:
        self._idx: dict[str, list[Hit]] = defaultdict(list)

    def _add(self, name: str, source: str, entity_id: str) -> None:
        key = normalise_name(name)
        if key:
            self._idx[key].append(Hit(source, entity_id, name))

    @classmethod
    def build(cls, sanctions_csv: Path, icij_dir: Path) -> "NameIndex":
        ix = cls()
        for r in _read_sanctions(sanctions_csv).itertuples():
            for n in [r.name, *r.aliases.split(";")]:
                if n.strip():
                    ix._add(n.strip(), "opensanctions", r.id)
        for f in ("nodes-entities", "nodes-officers", "nodes-intermediaries"):
            for nid, n in _names(icij_dir / f"{f}.csv").items():
                if n:
                    ix._add(n, "icij", str(nid))
        return ix

    def match(self, name: str) -> list[Hit]:
        return list(self._idx.get(normalise_name(name), []))

    def __len__(self) -> int:
        return len(self._idx)
