import math
from pathlib import Path

import pytest

from live.profiles import build_profiles, fit_ibm, fit_paysim, fit_saml_d, parse_ibm_patterns, saml_d_examples, to_inr, load_profiles, save_profiles

IBM_HEADER = "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,Amount Paid,Payment Currency,Payment Format,Is Laundering\n"
IBM_ROWS = [
    "2022/09/01 10:00,010,A1,011,B1,100.0,US Dollar,100.0,US Dollar,ACH,0",
    "2022/09/01 11:00,010,A1,012,B2,250.0,US Dollar,250.0,US Dollar,Wire,0",
    "2022/09/02 12:00,013,A2,011,B1,40.0,Euro,40.0,Euro,Cheque,0",
    "2022/09/02 13:00,013,A2,014,B3,900.0,Rupee,900.0,Rupee,Cash,0",
    "2022/09/02 03:00,015,A3,011,B1,5000.0,US Dollar,5000.0,US Dollar,ACH,1",
    "2022/09/03 03:30,015,A3,012,B2,7000.0,US Dollar,7000.0,US Dollar,ACH,1",
]


def ibm_dir(tmp_path: Path) -> Path:
    d = tmp_path / "ibm_aml"
    d.mkdir()
    (d / "HI-Small_Trans.csv").write_text(IBM_HEADER + "\n".join(IBM_ROWS) + "\n")
    return tmp_path


def test_fit_ibm_ignores_laundering_rows_and_normalises_weights(tmp_path):
    r = fit_ibm(ibm_dir(tmp_path) / "ibm_aml" / "HI-Small_Trans.csv")
    assert r["hourly_weights"][3] == 0
    assert sum(r["hourly_weights"]) == pytest.approx(1)
    assert sum(r["weekday_weights"]) == pytest.approx(1)
    assert len(r["out_degree_quantiles"]) == 101
    assert r["tx_per_account_day"] > 0


def test_amounts_rescaled_to_target_median(tmp_path):
    p = build_profiles(ibm_dir(tmp_path))
    m = sum(p.channel_mix[c] * p.amount_log_quantiles[c][50] for c in p.channel_mix)
    assert math.exp(m) == pytest.approx(1500, rel=0.1)


def test_optional_datasets_absent_is_fine(tmp_path):
    p = build_profiles(ibm_dir(tmp_path))
    assert p.sources == ["ibm"]
    assert p.rhythm_source == "default"
    assert min(p.hourly_weights[1:6]) < max(p.hourly_weights) / 3
    assert p.hourly_weights != p.ibm_hourly_weights
    assert p.mobile_money_mix is None
    out = tmp_path / "p.json"
    save_profiles(p, out)
    assert load_profiles(out) == p


def test_parse_ibm_patterns_reads_typology_and_indices(tmp_path):
    f = tmp_path / "pat.txt"
    f.write_text(
        "BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 16-degree Fan-Out\n"
        "2022/09/01 00:06,021,SRC,012,D1,10.0,Euro,10.0,Euro,ACH,1\n"
        "2022/09/01 01:06,021,SRC,013,D2,10.0,Euro,10.0,Euro,ACH,1\n"
        "2022/09/01 02:06,021,SRC,014,D3,10.0,Euro,10.0,Euro,Wire,1\n"
        "END LAUNDERING ATTEMPT - FAN-OUT\n"
    )
    (ex,) = parse_ibm_patterns(f)
    assert ex.typology == "FAN-OUT" and len(ex.steps) == 3
    assert {s["from_idx"] for s in ex.steps} == {0}
    assert len({s["to_idx"] for s in ex.steps}) == 3
    assert ex.steps[2]["offset_minutes"] == 120 and ex.steps[2]["channel"] == "RTGS"


def test_to_inr_known_and_unknown_currency():
    assert to_inr(1, "US Dollar") > 0
    with pytest.raises(ValueError):
        to_inr(1, "Zorkmid")


def test_saml_and_paysim_fitters_and_examples(tmp_path):
    s = tmp_path / "saml_d"
    s.mkdir()
    (s / "x.csv").write_text(
        "Time,Date,Sender_account,Receiver_account,Amount,Payment_currency,Received_currency,Sender_bank_location,Receiver_bank_location,Payment_type,Is_laundering,Laundering_type\n"
        "10:00:00,2023-01-01,1,2,100,UK pounds,UK pounds,UK,UK,ACH,0,Normal_Small_Fan_Out\n"
        "11:00:00,2023-01-01,3,4,900,UK pounds,Dirham,UK,UAE,Cross-border,1,Structuring\n"
        "12:00:00,2023-01-01,3,5,900,UK pounds,Dirham,UK,UAE,Cross-border,1,Structuring\n"
        "13:00:00,2023-01-01,5,6,900,UK pounds,Dirham,UK,UAE,Cross-border,1,Structuring\n"
        "14:00:00,2023-01-01,8,9,50,UK pounds,Dirham,UK,UAE,Cross-border,1,Structuring\n"
    )
    f = fit_saml_d(s, min_group=1)
    assert f["hourly_weights"][10] == pytest.approx(0.2) and sum(f["weekday_weights"]) == pytest.approx(1)
    d = ibm_dir(tmp_path)
    (d / "saml_d").mkdir()
    (d / "saml_d" / "x.csv").write_text((s / "x.csv").read_text())
    assert build_profiles(d).rhythm_source == "saml_d"
    assert f["high_risk_countries"] == ["UAE"] and 0 < f["cross_border_share"] <= 1
    (ex,) = saml_d_examples(s)
    assert ex.typology == "Structuring" and len(ex.steps) == 3 and ex.steps[0]["from_idx"] == 0
    assert saml_d_examples(tmp_path / "none") == [] and fit_saml_d(tmp_path / "none") is None
    pdir = tmp_path / "paysim"
    pdir.mkdir()
    (pdir / "p.csv").write_text(
        "step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,oldbalanceDest,newbalanceDest,isFraud,isFlaggedFraud\n"
        "1,PAYMENT,10,a,0,0,b,0,0,0,0\n1,CASH_OUT,10,a,0,0,b,0,0,0,0\n1,PAYMENT,10,a,0,0,b,0,0,0,0\n"
    )
    assert fit_paysim(pdir)["mobile_money_mix"]["PAYMENT"] == pytest.approx(2 / 3)
    assert fit_paysim(tmp_path / "none") is None


def test_pattern_amounts_land_on_profile_scale(tmp_path):
    p = build_profiles(ibm_dir(tmp_path))
    f = tmp_path / "pat.txt"
    f.write_text(
        "BEGIN LAUNDERING ATTEMPT - CYCLE:  x\n"
        "2022/09/01 00:06,021,A,012,B,10.0,Euro,10.0,Euro,ACH,1\n"
        "END LAUNDERING ATTEMPT - CYCLE\n"
    )
    raw = parse_ibm_patterns(f)[0].steps[0]["amount_inr"]
    scaled = parse_ibm_patterns(f, log_shift=p.inr_log_shift)[0].steps[0]["amount_inr"]
    assert scaled == pytest.approx(raw * math.exp(p.inr_log_shift))
    f.write_text(f.read_text().replace("ACH", "Barter"))
    with pytest.raises(ValueError):
        parse_ibm_patterns(f)


def test_saml_unknown_currency_raises(tmp_path):
    s = tmp_path / "saml_d"
    s.mkdir()
    row = "10:00:00,2023-01-01,{a},{b},9,Zorkmid,Euro,UK,UK,ACH,1,T\n"
    (s / "x.csv").write_text(
        "Time,Date,Sender_account,Receiver_account,Amount,Payment_currency,Received_currency,Sender_bank_location,Receiver_bank_location,Payment_type,Is_laundering,Laundering_type\n"
        + row.format(a=1, b=2) + row.format(a=2, b=3) + row.format(a=3, b=4))
    with pytest.raises(ValueError):
        saml_d_examples(s)
