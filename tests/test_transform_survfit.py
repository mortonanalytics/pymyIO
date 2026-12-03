"""Tests for transform_survfit — design §Slice 5, contract row `survfit`."""

from __future__ import annotations

import json
import warnings

import pytest

from pymyio.transforms import transform_survfit


def _subjects(times, statuses):
    return [
        {"t": float(times[i]), "s": int(statuses[i]), "_source_key": f"r{i + 1}"}
        for i in range(len(times))
    ]


def test_survfit_all_events_kaplan_meier():
    """10 subjects, all events at 1..10 -> anchor + 10 steps, S drops 1.0 -> 0.0."""
    recs = _subjects(list(range(1, 11)), [1] * 10)
    out, meta = transform_survfit(recs, {"time": "t", "status": "s"}, None)
    assert len(out) == 11
    assert out[0] == {"time": 0.0, "surv": 1.0, "ci_lower": 1.0, "ci_upper": 1.0,
                      "n_risk": 10, "n_event": 0, "censored": 0, "_source_key": "km_1"}
    expected = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0]
    for row, s in zip(out, expected):
        assert row["surv"] == pytest.approx(s, abs=1e-12)


def test_survfit_all_censored_survival_stays_one():
    """All status=0: the curve stays at 1 and every subject is a censor row."""
    recs = _subjects(list(range(1, 6)), [0] * 5)
    out, _ = transform_survfit(recs, {"time": "t", "status": "s"}, None)
    for row in out:
        assert row["surv"] == 1.0
    assert sum(row["censored"] for row in out) == 5


def test_survfit_greenwood_ci_and_censor_rows_match_r():
    """Values from R myIO transform_survfit() on the same five subjects."""
    recs = _subjects([1, 2, 3, 4, 5], [1, 0, 1, 1, 0])
    out, meta = transform_survfit(recs, {"time": "t", "status": "s"}, None)
    curve = [r for r in out if r["censored"] == 0]
    assert [r["time"] for r in curve] == [0.0, 1.0, 3.0, 4.0, 5.0]
    assert [r["surv"] for r in curve] == pytest.approx([1, 0.8, 0.5333333, 0.2666667, 0.2666667])
    # S +/- z * S * sqrt(Greenwood), clipped to [0, 1]
    assert curve[1]["ci_lower"] == pytest.approx(0.8 - 1.959964 * 0.8 * (1 / 20) ** 0.5, abs=1e-6)
    assert curve[1]["ci_upper"] == 1.0
    censor = [r for r in out if r["censored"] == 1]
    assert [(r["time"], r["_source_key"]) for r in censor] == [(2.0, "r2"), (5.0, "r5")]
    assert censor[0]["surv"] == pytest.approx(0.8)
    assert meta["name"] == "survfit"


def test_survfit_invalid_status_raises():
    recs = [{"t": 1.0, "s": "alive"}]
    with pytest.raises(ValueError, match="status"):
        transform_survfit(recs, {"time": "t", "status": "s"}, None)


def test_survfit_negative_time_is_dropped_with_warning():
    recs = [{"t": -1.0, "s": 1}, {"t": 1.0, "s": 1}]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        out, _ = transform_survfit(recs, {"time": "t", "status": "s"}, None)
    assert any("negative" in str(w.message).lower() for w in caught)


def test_survfit_json_safe():
    recs = _subjects([1, 2, 3, 4, 5], [1, 0, 1, 1, 0])
    out, meta = transform_survfit(recs, {"time": "t", "status": "s"}, None)
    json.dumps(out, allow_nan=False)
    json.dumps(meta, allow_nan=False)
