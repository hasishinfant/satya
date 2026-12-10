from statistics import NormalDist

from app import scenarios


def test_range_contains_the_forecast_and_widens_for_thin_bands():
    mid, edge = scenarios.probability_range(0.50), scenarios.probability_range(0.60)
    assert mid["low"] < 0.50 < mid["high"]
    assert edge["low"] < 0.60 < edge["high"]
    assert (edge["high"] - edge["low"]) > (mid["high"] - mid["low"])  # far fewer past forecasts up there


def test_scenarios_are_consistent_with_the_probability():
    s = scenarios.scenarios(0.6, 0.25)
    bear, base, bull = (c["excess_return"] for c in s["cases"])
    assert bear < 0 < base < bull
    sd = 0.25 * (20 / 252) ** 0.5
    assert abs(NormalDist(base, sd).cdf(0) - 0.4) < 0.01  # P(lag NIFTY) = 1 - P(beat)
    assert scenarios.scenarios(0.5, 0.25)["cases"][1]["excess_return"] == 0
    assert scenarios.scenarios(0.6, None) is None


def test_forecast_carries_range_and_scenarios(client):
    f = client.post("/api/analyze", json={"ticker": "TEST"}).json()["forecast"]
    assert f["range"]["low"] <= f["probability"] <= f["range"]["high"]
    assert [c["name"] for c in f["scenarios"]["cases"]] == ["Bear case", "Base case", "Bull case"]
    assert f["tested_edge"]["edge"] in ("up", "down", "none")
    assert f["tested_edge"]["band"][0] <= f["statistical_prior"] <= f["tested_edge"]["band"][1]
