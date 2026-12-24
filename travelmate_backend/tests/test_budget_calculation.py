"""
Regression tests for Priority 1: Budget Calculation and Consistency.

Verifies:
1. Initial trip plan generation populates reasonable non-zero estimates for all
   expense categories (hotel, transportation, food, activities, misc, reserve).
2. Package selection recalculates the budget using the unified allocate_budget service,
   accounts for package amenities without double-charging, and never sets categories to 0.
3. Hotel selection recalculates budget consistently, scales flexible costs appropriately,
   and persists the updated budget in the conversation session.
4. Over-budget scenario (fixed costs > total budget) never collapses flexible
   categories (food, transportation, activities, misc) to 0 and correctly reports
   Over Budget status with alternative hotel recommendations.
5. All calculations (estimated_total, cost_per_traveler, cost_per_day, remaining_budget,
   health status) are strictly consistent and sum exactly.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.user import User
from app.models.conversation import ConversationSession
from app.models.destination import Destination
from app.models.partner import Partner
from app.models.hotel import Hotel
from app.models.package import Package
from app.services.auth_utils import hash_password
from app.services.budget_optimizer import allocate_budget, parse_total_budget


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db(db_engine):
    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
    app.dependency_overrides.clear()


def _seed_shimla_environment(db):
    """Seed Shimla destination with expensive and budget hotels, and a tour package."""
    dest = Destination(
        name="Shimla",
        country="India",
        description="Hill station in Himachal Pradesh",
        lat=31.1048,
        lon=77.1734,
        tags="Hill Station,Himachal Pradesh,Shimla,Relaxing",
        avg_rating=4.5,
    )
    db.add(dest)
    db.flush()

    user = User(
        username="shimla_partner",
        email="partner@shimla.local",
        password=hash_password("Pass123!"),
        role="partner",
    )
    db.add(user)
    db.flush()

    partner = Partner(
        owner_user_id=user.id,
        business_name="TravelMate Adventures",
        partner_type="tour_operator",
        status="approved",
    )
    db.add(partner)
    db.flush()

    # Expensive hotel (Homestay: 3800/night * 5 = 19,000)
    expensive_hotel = Hotel(
        destination_id=dest.id,
        partner_id=partner.id,
        name="Shimla Homestay Retreat",
        price_per_night=3800.0,
        star_rating=4.5,
        accommodation_type="homestay",
        price_tier="medium",
        amenities="WiFi,Breakfast",
    )
    # Budget hotel (Budget Inn: 1800/night * 5 = 9,000)
    cheap_hotel = Hotel(
        destination_id=dest.id,
        partner_id=partner.id,
        name="Shimla Budget Inn",
        price_per_night=1800.0,
        star_rating=3.8,
        accommodation_type="hotel",
        price_tier="low",
        amenities="WiFi",
    )
    db.add(expensive_hotel)
    db.add(cheap_hotel)

    # Explorer tour package (8500 total, 3 days, breakfast + guided tours + local transport)
    pkg = Package(
        destination_id=dest.id,
        partner_id=partner.id,
        title="Shimla Explorer Tour",
        price_per_package=8500.0,
        duration_days=3,
        capacity=8,
        price_tier="medium",
        amenities="Guided tours,Local transport,Sightseeing pass,Breakfast",
        category="tour_operator",
    )
    db.add(pkg)
    db.flush()

    plan = {
        "trip_overview": {
            "origin": "Delhi",
            "destination": "Shimla",
            "duration_days": 5,
            "travelers": 2,
            "budget": "30000",
            "primary_destination": "Shimla",
        },
        "destinations": [
            {
                "id": dest.id,
                "name": "Shimla",
                "recommended_hotels": [
                    {
                        "id": expensive_hotel.id,
                        "name": expensive_hotel.name,
                        "price_per_night": expensive_hotel.price_per_night,
                    },
                    {
                        "id": cheap_hotel.id,
                        "name": cheap_hotel.name,
                        "price_per_night": cheap_hotel.price_per_night,
                    },
                ],
                "recommended_packages": [
                    {
                        "id": pkg.id,
                        "title": pkg.title,
                        "price_per_package": pkg.price_per_package,
                    }
                ],
            }
        ],
        "budget": {},
        "day_wise_itinerary": [],
    }

    session = ConversationSession(
        session_id="shimla-test-session",
        messages=[],
        slots={"duration_days": 5, "travelers": 2, "budget": "30000", "travel_style": "relaxing"},
        status="ready",
        generated_plan=plan,
    )
    db.add(session)
    db.commit()
    return dest, expensive_hotel, cheap_hotel, pkg, session


class TestBudgetCalculationRegression:
    def test_initial_budget_allocation_populates_all_categories_non_zero(self, db):
        """Initial plan generation budget for 30,000 Shimla trip must have non-zero flexible estimates."""
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        slots = {"budget": "30000", "travel_style": "relaxing", "duration_days": 5, "travelers": 2}
        budget = allocate_budget(
            db,
            slots=slots,
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel=None,
            selected_package=None,
        )

        breakdown = budget["breakdown"]
        # Ensure every single category is initialized and non-zero
        assert breakdown["hotel"] > 0, "Hotel cost should be initialized from top candidate hotel"
        assert breakdown["transportation"] > 0, "Transportation must never be 0"
        assert breakdown["food"] > 0, "Food must never be 0"
        assert breakdown["activities"] > 0, "Activities must never be 0"
        assert breakdown["miscellaneous"] > 0, "Miscellaneous must never be 0"
        assert breakdown["emergency_reserve"] == 3000, "Emergency reserve should be 10% of 30,000"

        # Math consistency
        assert budget["estimated_total"] == sum(breakdown.values())
        assert budget["remaining_budget"] == 30000 - budget["estimated_total"]
        assert budget["cost_per_traveler"] == round(budget["estimated_total"] / 2)
        assert budget["cost_per_day"] == round(budget["estimated_total"] / 5)
        assert budget["status"] in ("Within Budget", "Near Budget Limit", "Over Budget")

    def test_package_selection_in_shimla_scenario_never_shows_zero_for_flexible_categories(self, db, client):
        """
        In the Shimla scenario (budget ₹30,000, 5 days, 2 travelers):
        Default hotel = ₹19,000 (3,800/night * 5)
        Package = ₹8,500
        Emergency reserve = ₹3,000
        Total fixed = ₹30,500 > 30,000.
        Transportation, food, activities, misc must NEVER collapse to ₹0!
        """
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        res = client.post("/packages/select", json={
            "session_id": session.session_id,
            "destination_id": dest.id,
            "package_id": pkg.id,
        })
        assert res.status_code == 200
        data = res.json()
        budget = data["plan"]["budget"]
        breakdown = budget["breakdown"]

        # Default nights = max(0, 5 - 1) = 4, 2 travelers / 2 per room = 1 room
        assert budget["nights"] == 4
        assert budget["rooms_needed"] == 1
        assert breakdown.get("package") == 8500
        assert breakdown["hotel"] == 15200
        assert breakdown["emergency_reserve"] == 3000

        # CRITICAL REGRESSION: Transportation, food, activities, misc MUST NOT BE ZERO!
        assert breakdown["transportation"] > 0, f"Expected non-zero transportation, got {breakdown['transportation']}"
        assert breakdown["food"] > 0, f"Expected non-zero food, got {breakdown['food']}"
        assert breakdown["activities"] > 0, f"Expected non-zero activities, got {breakdown['activities']}"
        assert breakdown["miscellaneous"] > 0, f"Expected non-zero misc, got {breakdown['miscellaneous']}"

        # Status must correctly indicate Over Budget
        assert budget["status"] == "Over Budget"
        assert budget["remaining_budget"] < 0
        assert budget["estimated_total"] == sum(breakdown.values())
        assert len(budget["alternative_hotels"]) > 0, "Must recommend cheaper alternative hotels when over budget"

    def test_selecting_cheaper_hotel_recalculates_budget_and_updates_status(self, db, client):
        """
        After selecting a cheaper hotel (Shimla Budget Inn: 1800/night * 5 = 9,000),
        budget recalculates, flexible costs absorb the remaining budget, and status transitions.
        """
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        # 1. First select package (putting the plan into over-budget state with expensive hotel)
        client.post("/packages/select", json={
            "session_id": session.session_id,
            "destination_id": dest.id,
            "package_id": pkg.id,
        })

        # 2. Now select cheaper hotel (Shimla Budget Inn: 1800/night * 4 nights = 7200)
        res = client.post("/hotels/select", json={
            "session_id": session.session_id,
            "destination_id": dest.id,
            "hotel_id": cheap_hotel.id,
        })
        assert res.status_code == 200
        data = res.json()
        budget = data["plan"]["budget"]
        breakdown = budget["breakdown"]

        # Hotel cost should now be 7200
        assert breakdown["hotel"] == 7200
        assert breakdown["package"] == 8500
        assert breakdown["emergency_reserve"] == 3000

        # Flexible costs should be positive and non-zero
        assert breakdown["transportation"] > 0
        assert breakdown["food"] > 0
        assert breakdown["activities"] > 0
        assert breakdown["miscellaneous"] > 0

        # Savings-oriented: total budget (₹30,000) is a ceiling, not a mandatory target
        assert budget["estimated_total"] == sum(breakdown.values())
        assert budget["estimated_total"] < 30000
        assert budget["remaining_budget"] == 30000 - budget["estimated_total"]
        assert budget["remaining_budget"] > 0
        assert budget["potential_savings"] == budget["remaining_budget"]
        assert budget["savings_pct"] > 0
        assert budget["status"] == "Within Budget"
        assert budget["cost_per_traveler"] == round(budget["estimated_total"] / 2)
        assert budget["cost_per_day"] == round(budget["estimated_total"] / 5)

        # Verify DB persistence
        db.expire_all()
        reloaded = db.query(ConversationSession).filter(
            ConversationSession.session_id == session.session_id
        ).first()
        saved_budget = reloaded.generated_plan["budget"]
        assert saved_budget["breakdown"]["hotel"] == 7200
        assert saved_budget["estimated_total"] == budget["estimated_total"]
        assert saved_budget["potential_savings"] == budget["potential_savings"]

    def test_savings_oriented_budget_does_not_exhaust_30000_limit_and_recalculates_on_changes(self, db):
        """
        With a ₹30,000 budget ceiling (5 days, 2 travelers, Budget Inn ₹1,800/night),
        flexible costs stay realistic instead of inflating to exhaust ₹30,000.
        """
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        cheap_hotel_dict = {"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 1800.0}
        exp_hotel_dict = {"id": expensive_hotel.id, "name": expensive_hotel.name, "price_per_night": 3800.0}

        base_budget = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 5, "travelers": 2},
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel=cheap_hotel_dict,
        )
        assert base_budget["breakdown"]["hotel"] == 7200
        assert base_budget["breakdown"]["emergency_reserve"] == 3000
        assert base_budget["estimated_total"] < 30000
        assert base_budget["remaining_budget"] > 0
        assert base_budget["potential_savings"] == base_budget["remaining_budget"]
        assert base_budget["status"] == "Within Budget"

        # Higher preference (flight + adventure) raises relevant flexible estimates without burning all budget
        pref_budget = allocate_budget(
            db,
            slots={
                "budget": "30000",
                "duration_days": 5,
                "travelers": 2,
                "transport_pref": "flight",
                "travel_style": "adventure",
                "interests": "trekking,paragliding,rafting",
            },
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel=cheap_hotel_dict,
        )
        assert pref_budget["breakdown"]["transportation"] > base_budget["breakdown"]["transportation"]
        assert pref_budget["breakdown"]["activities"] > base_budget["breakdown"]["activities"]
        assert pref_budget["breakdown"]["miscellaneous"] == base_budget["breakdown"]["miscellaneous"]
        assert pref_budget["estimated_total"] <= 30000
        assert pref_budget["potential_savings"] < base_budget["potential_savings"]

        # Switching to a pricier hotel recalculates savings downward accurately
        pricier_budget = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 5, "travelers": 2},
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel=exp_hotel_dict,
        )
        assert pricier_budget["breakdown"]["hotel"] == 15200
        assert pricier_budget["status"] == "Over Budget"
        assert pricier_budget["remaining_budget"] < 0
        assert pricier_budget["potential_savings"] == 0
        assert pricier_budget["savings_pct"] == 0.0

        # Selecting a package updates savings vs. no-package estimate
        pkg_dict = {
            "id": pkg.id,
            "title": pkg.title,
            "price_per_package": 8500.0,
            "duration_days": 3,
            "amenities": "Guided tours,Local transport,Sightseeing pass,Breakfast",
            "category": "tour_operator",
        }
        pkg_budget = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 5, "travelers": 2},
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel=cheap_hotel_dict,
            selected_package=pkg_dict,
        )
        assert pkg_budget["breakdown"]["package"] == 8500
        assert pkg_budget["estimated_total"] < 30000
        assert pkg_budget["potential_savings"] > 0
        assert pkg_budget["potential_savings"] != base_budget["potential_savings"]

    def test_over_budget_scenario_with_low_total_budget(self, db):
        """When user has a low budget (₹15,000) for 5 days 2 travelers, estimates remain non-zero and Over Budget is flagged."""
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        slots = {"budget": "15000", "travel_style": "relaxing", "duration_days": 5, "travelers": 2}
        budget = allocate_budget(
            db,
            slots=slots,
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_hotel={"id": expensive_hotel.id, "name": expensive_hotel.name, "price_per_night": 3800.0},
        )

        breakdown = budget["breakdown"]
        assert breakdown["hotel"] == 15200
        assert breakdown["emergency_reserve"] == 1500
        assert breakdown["transportation"] > 0
        assert breakdown["food"] > 0
        assert breakdown["activities"] > 0
        assert breakdown["miscellaneous"] > 0

        assert budget["status"] == "Over Budget"
        assert budget["remaining_budget"] < 0
        assert budget["estimated_total"] == sum(breakdown.values())
        assert budget["cost_per_traveler"] == round(budget["estimated_total"] / 2)
        assert budget["cost_per_day"] == round(budget["estimated_total"] / 5)

    def test_package_including_hotel_avoids_double_charging_accommodation(self, db):
        """When package explicitly includes hotel accommodation, separate hotel is not charged."""
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        all_in_one_pkg = {
            "id": 999,
            "title": "Shimla Luxury All-Inclusive Stay & Tour",
            "price_per_package": 25000.0,
            "amenities": "Hotel stay included,Breakfast,Guided tours",
            "description": "5-day package including stay at 4-star resort with sightseeing.",
            "includes_hotel": True,
        }

        slots = {"budget": "40000", "travel_style": "luxury", "duration_days": 5, "travelers": 2}
        budget = allocate_budget(
            db,
            slots=slots,
            duration_days=5,
            travelers=2,
            destination_id=dest.id,
            selected_package=all_in_one_pkg,
        )

        breakdown = budget["breakdown"]
        assert breakdown["hotel"] == 0, "Hotel stay already included in package, should not be double-charged"
        assert breakdown["package"] == 25000
        assert breakdown["transportation"] > 0
        assert breakdown["food"] > 0
        assert breakdown["activities"] > 0
        assert breakdown["miscellaneous"] > 0
        assert budget["estimated_total"] == sum(breakdown.values())

    def test_default_nights_zero_for_day_trip_and_respects_explicit_nights_and_occupancy(self, db):
        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        day_trip = allocate_budget(
            db,
            slots={"budget": "10000", "duration_days": 1, "travelers": 4},
            duration_days=1,
            travelers=4,
            destination_id=dest.id,
            selected_hotel={"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 1800.0},
        )
        assert day_trip["nights"] == 0
        assert day_trip["rooms_needed"] == 0
        assert day_trip["breakdown"]["hotel"] == 0

        explicit_and_quad = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 4, "nights": 2, "travelers": 4},
            duration_days=4,
            travelers=4,
            destination_id=dest.id,
            selected_hotel={"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 1800.0, "max_occupancy": 4},
        )
        assert explicit_and_quad["nights"] == 2
        assert explicit_and_quad["rooms_needed"] == 1
        assert explicit_and_quad["breakdown"]["hotel"] == 3600

        default_double = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 4, "travelers": 4},
            duration_days=4,
            travelers=4,
            destination_id=dest.id,
            selected_hotel={"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 1800.0},
        )
        assert default_double["nights"] == 3
        assert default_double["rooms_needed"] == 2
        assert default_double["breakdown"]["hotel"] == 10800

    def test_package_uses_actual_nights_and_unverified_pricing_basis_warning(self, db):
        from app.services.package_recommender import recommend_packages

        dest, expensive_hotel, cheap_hotel, pkg, session = _seed_shimla_environment(db)

        recs = recommend_packages(db, dest.id, {"duration_days": 3, "travelers": 2, "budget": "medium"})
        assert recs and recs[0]["pricing_basis"] is None

        pkg_with_2_nights = {
            "id": 1001,
            "title": "3D/2N Stay Package",
            "price_per_package": 8000.0,
            "duration_days": 3,
            "nights": 2,
            "capacity": 2,
            "includes_hotel": True,
            "amenities": ["Hotel Stay"],
        }
        budget = allocate_budget(
            db,
            slots={"budget": "30000", "duration_days": 4, "travelers": 4},
            duration_days=4,
            travelers=4,
            destination_id=dest.id,
            selected_hotel={"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 2000.0},
            selected_package=pkg_with_2_nights,
        )
        # 4-day trip => 3 nights, package covers 2 nights => 1 uncovered night * 2 rooms * 2000 = 4000
        assert budget["nights"] == 3
        assert budget["package_nights"] == 2
        assert budget["uncovered_nights"] == 1
        assert budget["breakdown"]["hotel"] == 4000
        assert budget["breakdown"]["package"] == 8000
        assert any("pricing basis" in w.lower() for w in budget["compatibility_warnings"])
        assert any("capacity" in w.lower() for w in budget["compatibility_warnings"])

        per_person_pkg = {**pkg_with_2_nights, "pricing_basis": "per_person", "capacity": 6}
        pp_budget = allocate_budget(
            db,
            slots={"budget": "50000", "duration_days": 4, "travelers": 4},
            duration_days=4,
            travelers=4,
            destination_id=dest.id,
            selected_hotel={"id": cheap_hotel.id, "name": cheap_hotel.name, "price_per_night": 2000.0},
            selected_package=per_person_pkg,
        )
        assert pp_budget["breakdown"]["package"] == 32000
        assert not any("pricing basis" in w.lower() for w in pp_budget["compatibility_warnings"])

    def test_refinement_refreshes_selected_destination_on_destination_change(self, db):
        from unittest.mock import patch
        from app.services.refinement_engine import apply_refinement, _keyword_fallback

        dest_puri = Destination(name="Puri", country="India", state="Odisha", lat=19.8135, lon=85.8312, category="Heritage")
        dest_pondy = Destination(name="Pondicherry", country="India", state="Puducherry", lat=11.9416, lon=79.8083, category="Beach")
        db.add_all([dest_puri, dest_pondy])
        db.flush()

        updated_slots, change_type, _rem, _reply = _keyword_fallback("Change destination from Puri to Pondicherry")
        assert change_type == "destination"
        assert updated_slots.get("destination") == "Pondicherry"

        initial_plan = {
            "selected_destination": {"destination_id": dest_puri.id, "destination_name": "Puri"},
            "destinations": [{"id": dest_puri.id, "name": "Puri"}],
            "trip_overview": {"primary_destination": "Puri", "duration_days": 3, "travelers": 2},
            "budget": {},
            "day_wise_itinerary": [],
        }
        # Simulate generate_plan omitting selected_destination AND change_type misclassified as preference
        stub_pondy_plan = {
            "destinations": [{"id": dest_pondy.id, "name": "Pondicherry", "state": "Puducherry", "country": "India", "latitude": 11.9416, "longitude": 79.8083, "category": "Beach"}],
            "trip_overview": {"primary_destination": "Pondicherry", "duration_days": 3, "travelers": 2},
            "budget": {},
            "day_wise_itinerary": [],
        }
        with patch("app.services.refinement_engine.generate_plan", return_value=stub_pondy_plan):
            new_plan, new_slots = apply_refinement(
                db,
                current_slots={"destination": "Puri", "duration_days": 3, "travelers": 2, "budget": "20000", "travel_style": "cultural"},
                plan=initial_plan,
                change_type="preference",
                extracted_slots={"destination": "Pondicherry"},
                remove_package=False,
            )
        assert new_slots["destination"] == "Pondicherry"
        assert new_plan["selected_destination"]["destination_id"] == dest_pondy.id
        assert new_plan["selected_destination"]["destination_name"] == "Pondicherry"
        assert new_plan["selected_destination"]["state"] == "Puducherry"
