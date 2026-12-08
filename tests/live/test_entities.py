import csv
from pathlib import Path

from live.entities import NameIndex, load_offshore, load_sanctions, normalise_name

SCOLS = ["id", "schema", "name", "aliases", "birth_date", "countries", "addresses", "identifiers"]


def _sanctions(tmp_path: Path) -> Path:
    p = tmp_path / "s.csv"
    rows = [["w1", "CryptoWallet", "0xabc", "", "", "in", "", ""],
            ["r1", "Person", "Ivan Petrov", "", "", "ru", "", ""],
            ["i1", "Person", "Asha Rao", "A Rao;Asha R.", "", "in", "", ""]]
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(SCOLS)
        w.writerows(rows)
    return p


def _icij(tmp_path: Path) -> Path:
    d = tmp_path / "icij"
    d.mkdir()
    def put(name, header, rows):
        with (d / name).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
    put("nodes-entities.csv", ["node_id", "name", "jurisdiction_description", "countries"],
        [[1, "ACME HOLDINGS LIMITED", "Samoa", "India"], [2, "LONELY CO", "Panama", "Chile"]])
    put("nodes-officers.csv", ["node_id", "name"], [[10, "Jane Doe"], [11, "John Roe"]])
    put("nodes-intermediaries.csv", ["node_id", "name"], [[20, "Fonseca Services"]])
    put("relationships.csv", ["node_id_start", "node_id_end", "rel_type"],
        [[10, 1, "officer_of"], [11, 1, "officer_of"], [20, 1, "intermediary_of"], [20, 1, "registered_address"]])
    return d


def test_sanctions_prefers_india_and_filters_schema(tmp_path):
    rows = load_sanctions(_sanctions(tmp_path), limit=1)
    assert [r["entity_id"] for r in rows] == ["i1"]
    assert rows[0]["countries"] == ["in"] and rows[0]["sanctioned"] and rows[0]["source"] == "opensanctions"
    assert {r["entity_id"] for r in load_sanctions(_sanctions(tmp_path), limit=10)} == {"i1", "r1"}


def test_offshore_attaches_officers_and_intermediary(tmp_path):
    rows = load_offshore(_icij(tmp_path), limit=5)
    assert len(rows) == 1  # entity 2 has no officer
    r = rows[0]
    assert r["entity_id"] == "1" and r["jurisdiction"] == "Samoa" and r["source"] == "icij"
    assert sorted(r["officers"]) == ["Jane Doe", "John Roe"] and r["intermediary"] == "Fonseca Services"


def test_name_index_matches_suffix_and_case_variants(tmp_path):
    ix = NameIndex.build(_sanctions(tmp_path), _icij(tmp_path))
    assert len(ix.match("Acme Holdings Ltd.")) == 1
    assert ix.match("Acme") == []
    assert ix.match("a rao")[0].source == "opensanctions"
    assert normalise_name("Foo Pvt. Private Ltd") == "foo"
