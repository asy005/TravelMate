from unittest.mock import MagicMock, patch
import pytest

from app.services.budget_tiers import budget_tier
from app.services import geo_lookup, rag_engine
from app.services.route_optimizer import AttractionCoordinateResolver, optimize_day_route


def test_budget_tier_parses_numeric_budgets_with_duration_and_travelers():
    assert budget_tier("15000", duration_days=4, travelers=4) == "low"
    assert budget_tier("₹15,000", duration_days=4, travelers=4) == "low"
    assert budget_tier("30000", duration_days=5, travelers=2) == "medium"
    assert budget_tier("120000", duration_days=4, travelers=2) == "luxury"
    assert budget_tier("low") == "low"
    assert budget_tier("luxury") == "luxury"


def test_geo_lookup_open_meteo_validates_state_and_country(monkeypatch):
    monkeypatch.delenv("TESTING", raising=False)
    geo_lookup._GEOCODE_CACHE.clear()

    fake_resp = MagicMock()
    fake_resp.json.return_value = {
        "results": [
            {"name": "Puri", "admin1": "West Bengal", "country": "India", "country_code": "IN", "latitude": 22.0, "longitude": 88.0},
            {"name": "Puri", "admin1": "Odisha", "country": "India", "country_code": "IN", "latitude": 19.8135, "longitude": 85.8312},
        ]
    }
    fake_resp.raise_for_status.return_value = None

    with patch("requests.get", return_value=fake_resp):
        coords = geo_lookup.geocode_open_meteo("Puri", state="Odisha", country="India")
    assert coords == (19.8135, 85.8312)


def test_route_optimizer_rejects_outlier_coords_and_marks_unavailable():
    resolver = AttractionCoordinateResolver.get_instance()
    # Jagannath Temple in attractions.csv has bogus longitude 88.28 (~256 km east of Puri)
    assert resolver.resolve("Jagannath Temple", "Puri") is None
    # Puri beach has valid Puri coords
    pb = resolver.resolve("Puri beach", "Puri")
    assert pb is not None and abs(pb[1] - 85.82) < 0.1

    unmapped = optimize_day_route(
        [{"name": "Unknown Spot A"}, {"name": "Unknown Spot B"}],
        destination_name="NowhereCity",
    )
    assert unmapped["distance_available"] is False
    assert unmapped["distance_type"] == "unavailable"
    assert "unavailable" in unmapped["distance_display"].lower()


def test_opentripmap_401_disables_repeated_calls_and_falls_back():
    geo_lookup._OPENTRIPMAP_AUTH_FAILED = False
    mock_resp = MagicMock()
    mock_resp.status_code = 401
    try:
        with patch.dict("os.environ", {"OPENTRIPMAP_API_KEY": "bad-key"}):
            with patch("requests.get", return_value=mock_resp) as mock_get:
                first = geo_lookup.get_nearby_attractions(12.9716, 77.5946, max_results=4)
                second = geo_lookup.get_nearby_attractions(12.9716, 77.5946, max_results=4)
        assert mock_get.call_count == 1
        assert len(first) > 0 and len(second) > 0
    finally:
        geo_lookup._OPENTRIPMAP_AUTH_FAILED = False


def test_query_knowledge_base_calls_ensure_initialized_when_uninitialized():
    old_vs = rag_engine.vector_store
    rag_engine.vector_store = None
    try:
        with patch.object(rag_engine, "ensure_initialized") as mock_ensure:
            rag_engine.query_knowledge_base("Ooty adventure", destination_name="Ooty")
            mock_ensure.assert_called_once()
    finally:
        rag_engine.vector_store = old_vs
