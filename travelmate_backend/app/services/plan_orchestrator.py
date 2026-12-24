from app.services.ml_engine import ml_engine
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.models.destination import Destination
from app.services.rag_engine import query_knowledge_base
from app.services.weather_service import cached_weather
from app.services.route_service import get_route_osrm
from app.services.route_optimizer import optimize_day_route
from app.services.packing_service import generate_packing
from app.services.highlights_service import top_highlights_from_rag
from app.services.geo_lookup import guess_coordinates, get_nearby_attractions, resolve_and_persist_coordinates, _CITY_ALIASES
from app.services.llm_gateway import chat_completion, LLMGatewayError
from app.services.hotel_recommender import recommend_hotels
from app.services.package_recommender import (
    recommend_packages,
    should_recommend_packages,
)
from app.services.budget_optimizer import allocate_budget

def _climate_hint_from_tags(tags: str) -> str:
    tags = (tags or "").lower()

    if any(word in tags for word in ("tropical", "beach")):
        return "tropical"
    if any(word in tags for word in ("cold", "snow", "mountain")):
        return "cold"

    return "temperate"

def _ml_profile_from_slots(slots: Dict[str, Any]) -> Dict[str, Any]:
    from datetime import date, datetime

    style = str(slots.get("travel_style") or "relaxing").strip().lower()
    interests = str(slots.get("interests") or "").strip().lower()
    notes = str(slots.get("additional_notes") or "").strip().lower()
    combined = f"{interests} {style} {notes}"

    category_map = {
        "beach": "Beach",
        "beaches": "Beach",
        "coastal": "Beach",
        "seaside": "Beach",
        "sea": "Beach",
        "ocean": "Beach",
        "hill station": "Hill Station",
        "hill": "Hill Station",
        "hills": "Hill Station",
        "mountain": "Hill Station",
        "mountains": "Hill Station",
        "heritage": "Heritage",
        "historical": "Heritage",
        "history": "Heritage",
        "cultural": "Heritage",
        "temple": "Heritage",
        "monument": "Heritage",
        "forest": "Forest",
        "wildlife": "Forest",
        "jungle": "Forest",
        "safari": "Forest",
        "desert": "Desert",
        "adventure": "Adventure",
        "adventurous": "Adventure",
        "trekking": "Adventure",
        "rafting": "Adventure",
        "city": "Urban",
        "cities": "Urban",
        "urban": "Urban",
        "nature": "Forest",
    }

    found_cat = None
    for keyword, cat in category_map.items():
        if keyword in combined:
            found_cat = cat
            break

    if not found_cat:
        if "adventur" in style or "thrill" in style:
            found_cat = "Adventure"
        elif "cultur" in style or "heritage" in style or "spiritual" in style:
            found_cat = "Heritage"
        elif "nature" in style or "wildlife" in style:
            found_cat = "Forest"
        elif "relax" in style or "chill" in style or "romantic" in style:
            found_cat = "Beach"
        elif "family" in style:
            found_cat = "Hill Station"
        else:
            found_cat = "Beach"

    preferred_category = found_cat

    raw_budget = str(slots.get("budget") or "").strip().lower()
    digits = raw_budget.replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").strip()
    if digits.endswith("k"):
        try:
            digits = str(float(digits[:-1]) * 1000)
        except ValueError:
            pass

    try:
        amount = float(digits)
        days = max(1, int(slots.get("duration_days") or 3))
        ppl = max(1, int(slots.get("travelers") or 1))
        # Treat amounts >= 3000 as total trip budget when duration/travelers are known
        per_person_day = amount / (days * ppl) if amount >= 3000 else amount
        budget = "Low" if per_person_day <= 2500 else "Medium" if per_person_day <= 6000 else "High"
    except (TypeError, ValueError):
        budget_map = {
            "low": "Low",
            "budget": "Low",
            "cheap": "Low",
            "medium": "Medium",
            "moderate": "Medium",
            "high": "High",
            "luxury": "High",
        }
        budget = budget_map.get(raw_budget, "Medium")

    raw_date = slots.get("start_date")
    month = None
    try:
        if isinstance(raw_date, (date, datetime)):
            month = raw_date.month
        elif raw_date:
            month = datetime.fromisoformat(
                str(raw_date).replace("Z", "+00:00")
            ).month
    except (TypeError, ValueError):
        pass

    if month in (3, 4, 5):
        season = "Summer"
    elif month in (6, 7, 8, 9):
        season = "Monsoon"
    elif month == 10:
        season = "Autumn"
    elif month in (11, 12, 1, 2):
        season = "Winter"
    else:
        season = "Spring"

    return {
        "age": 30,
        "travel_style": style.title(),
        "budget": budget,
        "preferred_category": preferred_category,
        "preferred_season": season,
    }

def _find_ml_candidate_destinations(
    db: Session,
    slots: Dict[str, Any],
    max_results: int = 3,
) -> List[Destination]:
    requested_destination = str(slots.get("destination") or "").strip()
    profile = _ml_profile_from_slots(slots)
    category = profile["preferred_category"]

    results = []
    seen_ids = set()

    # If the user explicitly chose a destination, place it first
    if requested_destination:
        exact = (
            db.query(Destination)
            .filter(Destination.name.ilike(requested_destination))
            .first()
        )
        if exact:
            results.append(exact)
            seen_ids.add(exact.id)
            if exact.category:
                category = exact.category

    recommendations = ml_engine.recommend_profile(
        profile,
        top_k=20,
        category_filter=category,
    )

    pool: List[Destination] = []
    pool_ids = set(seen_ids)
    for item in recommendations:
        name = str(item.get("destination_name") or "").strip()
        if not name:
            continue

        destination = (
            db.query(Destination)
            .filter(Destination.name.ilike(name))
            .first()
        )

        if destination and destination.id not in pool_ids:
            pool.append(destination)
            pool_ids.add(destination.id)

        if len(pool) >= 15:
            break

    # If fewer than max_results found, complete with verified destinations from the same category
    if len(results) + len(pool) < max_results:
        fallback_q = db.query(Destination)
        if category and category.lower() != "adventure":
            fallback_q = fallback_q.filter(Destination.category == category)
        elif category and category.lower() == "adventure":
            from sqlalchemy import or_
            fallback_q = fallback_q.filter(
                or_(
                    Destination.category == "Adventure",
                    Destination.tags.ilike("%adventure%"),
                    Destination.tags.ilike("%trek%"),
                    Destination.tags.ilike("%rafting%"),
                    Destination.description.ilike("%adventure%"),
                )
            )
        fallbacks = (
            fallback_q
            .order_by(Destination.avg_rating.desc())
            .limit(15)
            .all()
        )
        for fb in fallbacks:
            if fb.id not in pool_ids:
                pool.append(fb)
                pool_ids.add(fb.id)
            if len(pool) >= 15:
                break

    # Budget-aware reranking: preserve ML order within feasible candidates while
    # prioritizing compatible destinations that actually fit (or come closest to)
    # the traveler's total budget for travelers/nights/rooms/transport/food/activities.
    slots_budget = slots.get("budget")
    duration_days = max(1, int(slots.get("duration_days") or 3))
    travelers = max(1, int(slots.get("travelers") or 1))
    if pool and slots_budget not in (None, ""):
        scored_pool = []
        for idx, dest in enumerate(pool):
            try:
                est = allocate_budget(
                    db,
                    slots,
                    duration_days,
                    travelers,
                    destination_id=dest.id,
                )
                est_total = float(est.get("estimated_total") or 0.0)
                tot_budget = float(est.get("total_budget") or 0.0)
                shortfall = max(0.0, est_total - tot_budget)
                feasible = est_total <= tot_budget
                scored_pool.append((0 if feasible else 1, shortfall, idx, dest))
            except Exception:
                scored_pool.append((1, float("inf"), idx, dest))
        scored_pool.sort(key=lambda item: (item[0], item[1], item[2]))
        ranked_pool = [item[3] for item in scored_pool]
    else:
        ranked_pool = pool

    for dest in ranked_pool:
        if dest.id not in seen_ids:
            results.append(dest)
            seen_ids.add(dest.id)
        if len(results) >= max_results:
            break

    return results[:max_results]

def _find_candidate_destinations(
    db: Session,
    slots: Dict[str, Any],
    max_results: int = 3,
) -> List[Destination]:
    interests = (slots.get("interests") or "").strip().lower()
    style = (slots.get("travel_style") or "").strip().lower()
    requested_destination = (slots.get("destination") or "").strip()

    query = db.query(Destination)

    if requested_destination:
        exact = query.filter(
            Destination.name.ilike(requested_destination)
        ).first()

        if exact:
            return [exact]

    terms = [
        term
        for term in (interests + " " + style).split()
        if len(term) > 2
    ]

    if terms:
        from sqlalchemy import or_

        conditions = []
        for term in terms:
            pattern = f"%{term}%"
            conditions.extend([
                Destination.tags.ilike(pattern),
                Destination.description.ilike(pattern),
                Destination.name.ilike(pattern),
            ])

        results = (
            query.filter(or_(*conditions))
            .order_by(Destination.avg_rating.desc())
            .limit(max_results)
            .all()
        )

        if results:
            return results

    return (
        db.query(Destination)
        .order_by(Destination.avg_rating.desc())
        .limit(max_results)
        .all()
    )

def _llm_explanation(
    destination: Destination,
    slots: Dict[str, Any],
) -> str:
    desc_hint = f" Known details: {destination.description}." if destination.description else ""
    tags_hint = f" Highlights/tags: {destination.tags}." if destination.tags else ""
    cat_hint = f" Category: {destination.category}." if getattr(destination, "category", None) else ""
    prompt = (
        f"In two short sentences, explain what {destination.name}, "
        f"{destination.country or 'India'}, offers for a traveler whose style is "
        f"'{slots.get('travel_style') or 'unspecified'}', interests are "
        f"'{slots.get('interests') or 'unspecified'}', and budget is "
        f"'{slots.get('budget') or 'unspecified'}'.{cat_hint}{desc_hint}{tags_hint} "
        "Use ONLY the destination's known characteristics, avoid inventing facts, and do not claim "
        "a style match if the destination's known category/tags do not support it."
    )

    try:
        result = chat_completion(
            [{"role": "user", "content": prompt}],
            json_mode=False,
            temperature=0.3,
            max_tokens=150,
        )
        return result.strip() or (
            f"{destination.name} offers {destination.category or 'distinctive'} experiences."
        )
    except (LLMGatewayError, Exception):
        desc = (destination.description or "").strip()
        tags = (destination.tags or "").strip()
        cat = (getattr(destination, "category", None) or "").strip()
        style = (slots.get("travel_style") or "preferred").strip()
        combined_meta = f"{desc} {tags} {cat}".lower()
        style_lower = style.lower()

        is_adventure_req = any(w in style_lower for w in ("adventur", "thrill", "trek"))
        has_adventure_feat = any(w in combined_meta for w in ("adventur", "trek", "rafting", "paragliding", "hill", "forest", "safari"))

        if desc and (not is_adventure_req or has_adventure_feat):
            return f"{destination.name} offers {desc.rstrip('.')}. It is well-suited for a {style} trip."
        if desc:
            return f"{destination.name} is known for its {cat or 'local'} character ({desc.rstrip('.')})."
        if tags:
            return f"{destination.name} is celebrated for its {tags}."
        return f"{destination.name} in {destination.country or 'India'} offers distinctive local and cultural attractions."

def _llm_travel_tips(
    destination_names: List[str],
    slots: Dict[str, Any],
) -> List[str]:
    prompt = (
        "Give four short, practical travel tips for "
        f"{', '.join(destination_names)}. Consider accessibility: "
        f"{slots.get('accessibility') or 'no special requirements'}; food: "
        f"{slots.get('food_pref') or 'no preference'}; transport: "
        f"{slots.get('transport_pref') or 'no preference'}. "
        "Return one tip per line."
    )

    try:
        response = chat_completion(
            [{"role": "user", "content": prompt}],
            json_mode=False,
            temperature=0.3,
            max_tokens=250,
        )

        tips = [
            line.strip("-• \t").strip()
            for line in response.splitlines()
            if line.strip()
        ]

        return tips[:5] or [
            "Check local weather before departure.",
            "Keep travel documents and booking details accessible.",
            "Confirm transport and attraction timings before visiting.",
        ]

    except Exception:
        return [
            "Check local weather before departure.",
            "Keep travel documents and booking details accessible.",
            "Confirm transport and attraction timings before visiting.",
        ]

import re
from typing import List, Optional

def _filter_foreign_destination_highlights(
    destination_name: str,
    highlights: Optional[List[str]],
    known_destinations: Optional[List[str]] = None,
) -> List[str]:
    if not destination_name or not destination_name.strip():
        return []

    destination = destination_name.strip()
    destination_key = destination.casefold()
    known_destinations = known_destinations or []

    foreign_destinations = [
        name.strip()
        for name in known_destinations
        if isinstance(name, str)
        and name.strip()
        and name.strip().casefold() != destination_key
    ]

    common_foreign_places = [
        "Tiruchirappalli",
        "Tiruchirapalli",
        "Trichy",
        "Rock Fort",
        "Railway Museum",
        "New Delhi",
        "Bangalore",
        "Bengaluru",
        "Jaipur",
        "Gokarna",
        "Ganpatipule",
        "Pondicherry",
        "Puducherry",
        "Goa",
    ]

    foreign_destinations.extend(
        place for place in common_foreign_places
        if place.casefold() != destination_key
    )

    foreign_pattern = None
    if foreign_destinations:
        alternatives = sorted(
            {re.escape(place) for place in foreign_destinations},
            key=len,
            reverse=True,
        )
        foreign_pattern = re.compile(
            r"\b(?:" + "|".join(alternatives) + r")\b",
            re.IGNORECASE,
        )

    result = []
    seen = set()

    for item in highlights or []:
        if not isinstance(item, str):
            continue

        text = " ".join(item.split()).strip()
        if len(text) < 20:
            continue

        if foreign_pattern and foreign_pattern.search(text):
            continue

        normalized = text.casefold()
        if normalized not in seen:
            result.append(text)
            seen.add(normalized)

    return result

def _resolve_verified_attractions(destination: Destination) -> List[Dict[str, Any]]:
    """Retrieve verified attraction records for a destination from CSV datasets or geo lookup."""
    dest_name = str(getattr(destination, "name", "") or "").strip()
    csv_id = getattr(destination, "csv_destination_id", None)
    attractions: List[Dict[str, Any]] = []

    try:
        from app.routes.destination_routes import _get_dest_attractions
        if not csv_id and dest_name:
            import csv
            from pathlib import Path
            for p in [
                Path(__file__).resolve().parents[3] / "datasets" / "destinations.csv",
                Path("datasets/destinations.csv"),
            ]:
                if p.exists() and p.is_file():
                    with open(p, "r", encoding="utf-8") as f:
                        for row in csv.DictReader(f):
                            if (row.get("destination_name") or "").strip().casefold() == dest_name.casefold():
                                csv_id = (row.get("destination_id") or "").strip().upper()
                                break
                    if csv_id:
                        break
        if csv_id:
            attractions = _get_dest_attractions(csv_id) or []
    except Exception:
        attractions = []

    if not attractions and dest_name:
        try:
            from app.services.route_optimizer import AttractionCoordinateResolver
            resolver = AttractionCoordinateResolver.get_instance()
            norm_city = dest_name.casefold()
            alias_city = _CITY_ALIASES.get(norm_city)
            city_keys = {norm_city}
            if alias_city:
                city_keys.add(alias_city)
            city_matches = [
                info for (c, _), info in resolver._by_city_and_name.items()
                if c in city_keys or any(k in c for k in city_keys)
            ]
            city_matches.sort(key=lambda x: x.get("rating", 0.0), reverse=True)
            attractions = city_matches
        except Exception:
            pass

    if not attractions:
        try:
            lat = getattr(destination, "lat", None)
            lon = getattr(destination, "lon", None)
            if (lat is None or lon is None) and dest_name:
                guessed = guess_coordinates(dest_name)
                if guessed:
                    lat, lon = guessed
            if lat is not None and lon is not None:
                attractions = get_nearby_attractions(lat, lon) or []
        except Exception:
            pass

    return attractions


def _day_wise_itinerary(
    destination: Destination,
    duration_days: int,
    highlights: List[str],
    day_activities: Optional[List[List[Dict[str, Any]]]] = None,
    slots: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    duration_days = max(1, min(int(duration_days or 3), 30))
    destination_name = str(
        getattr(destination, "name", "") or "your destination"
    ).strip()
    destination_state = str(getattr(destination, "state", "") or "").strip()
    destination_key = destination_name.casefold()
    slots = slots or {}
    food_pref = str(slots.get("food_pref") or "").strip()
    transport_pref = str(slots.get("transport_pref") or "").strip()
    travel_style = str(slots.get("travel_style") or "").strip()

    clean_highlights = _filter_foreign_destination_highlights(
        destination_name,
        highlights,
        [],
    )
    curated_itineraries = {
        "bangalore": [
            (
                "Start with a morning walk through Lalbagh Botanical Garden, visit the historic "
                "Bangalore Palace, and explore local South Indian specialties around Basavanagudi."
            ),
            (
                "Stroll through Cubbon Park, view the grand architecture of Vidhana Soudha, and "
                "spend the afternoon visiting the Visvesvaraya Industrial and Technological Museum."
            ),
            (
                "Plan an adventure excursion to Bannerghatta Biological Park safari or head towards "
                "Nandi Hills for trekking trails and panoramic valley views."
            ),
            (
                "Discover Bangalore's thriving cafe and craft brewing scene in Indiranagar or Koramangala, "
                "browsing local boutique shops and art galleries."
            ),
        ],
        "bengaluru": [
            (
                "Start with a morning walk through Lalbagh Botanical Garden, visit the historic "
                "Bangalore Palace, and explore local South Indian specialties around Basavanagudi."
            ),
            (
                "Stroll through Cubbon Park, view the grand architecture of Vidhana Soudha, and "
                "spend the afternoon visiting the Visvesvaraya Industrial and Technological Museum."
            ),
            (
                "Plan an adventure excursion to Bannerghatta Biological Park safari or head towards "
                "Nandi Hills for trekking trails and panoramic valley views."
            ),
            (
                "Discover Bangalore's thriving cafe and craft brewing scene in Indiranagar or Koramangala, "
                "browsing local boutique shops and art galleries."
            ),
        ],
        "shimla": [
            (
                "Stroll along Mall Road and Scandal Point, admire the colonial-era architecture "
                "of Christ Church, and browse local handicrafts at Lakkar Bazaar."
            ),
            (
                "Visit The Ridge for panoramic Himalayan views, then walk or take the ropeway "
                "up to Jakhoo Temple on Jakhoo Hill."
            ),
            (
                "Take a scenic day excursion to Kufri to explore cedar-lined nature trails, valley viewpoints, "
                "and surrounding alpine landscapes."
            ),
            (
                "Visit the peaceful surroundings of Chadwick Falls or enjoy a relaxed walk around "
                "the historic open greenery of Annandale."
            ),
            (
                "Take a quiet morning visit to Tara Devi Temple with sweeping mountain views, "
                "leaving time for local cafes and your return journey."
            ),
        ],
        "solang valley": [
            (
                "Explore Solang Valley and enjoy the mountain scenery. "
                "If operating, consider the Solang ropeway after checking "
                "current weather, ticket prices and opening times."
            ),
            (
                "Plan an adventure day around activities such as paragliding "
                "or zorbing, choosing only activities currently operating "
                "with a reputable provider. Confirm prices, weather limits "
                "and safety requirements before booking."
            ),
            (
                "Spend the morning enjoying the valley views and, if "
                "conditions permit, choose a suitable guided outdoor activity. "
                "Keep time for a relaxed meal and your onward journey."
            ),
            (
                "Use an extra day for another locally available outdoor "
                "experience or a scenic excursion nearby. Verify road access, "
                "weather and return transport before setting out."
            ),
        ],
        "ganpatipule": [
            (
                "Visit Shri Swayambhu Ganpati Temple, then walk along "
                "Ganpatipule Beach. Check temple timings and sea conditions."
            ),
            (
                "Explore Prachin Konkan Museum and learn about the region's "
                "traditional coastal life. Confirm opening times."
            ),
            (
                "Take a scenic drive towards Aare-Ware Beach for coastal "
                "views. Check road and sea conditions before visiting."
            ),
            (
                "If time permits, visit Jaigad Fort or the Keshavsut Memorial "
                "in nearby Malgund, allowing time for the return journey."
            ),
        ],
        "pondicherry": [
            (
                "Explore White Town's heritage streets and visit the "
                "Promenade during the cooler evening hours."
            ),
            (
                "Visit Sri Aurobindo Ashram respectfully, then explore nearby "
                "heritage streets and cafés. Check visitor rules."
            ),
            (
                "Visit Paradise Beach if access and ferry services are "
                "available. Confirm sea conditions before travelling."
            ),
            (
                "Visit Manakula Vinayagar Temple and browse local boutiques "
                "before departure."
            ),
        ],
        "gokarna": [
            (
                "Visit Mahabaleshwar Temple and explore Gokarna's town lanes, "
                "then walk along Main Beach near sunset."
            ),
            (
                "Visit Kudle Beach and enjoy the coastal scenery. Use marked "
                "paths and check sea conditions."
            ),
            (
                "Explore Om Beach and nearby viewpoints during daylight, "
                "arranging local transport if needed."
            ),
            (
                "Keep the final morning for a short town or beach visit, "
                "leaving enough time for your onward journey."
            ),
        ],
    }

    destination_itinerary = curated_itineraries.get(destination_key)

    fallback_activities = [
        (
            f"Explore {destination_name} and select a locally verified "
            "attraction that matches your interests. Check access and timings."
        ),
        (
            f"Choose a verified nature area, landmark or activity near "
            f"{destination_name}, checking travel time before leaving."
        ),
        (
            f"Explore another suitable local attraction around "
            f"{destination_name}, allowing time for meals and rest."
        ),
        (
            f"Keep time for a final local visit near {destination_name} "
            "and your onward journey."
        ),
    ]

    candidates: List[str] = []
    seen_normalized = set()

    def add_candidate(text: str):
        if not text or not isinstance(text, str):
            return
        cleaned = " ".join(text.split()).strip()
        if not cleaned:
            return
        norm = cleaned.casefold()
        if norm not in seen_normalized:
            seen_normalized.add(norm)
            candidates.append(cleaned)

    # 1. Curated destination itinerary if available
    if destination_itinerary:
        for act in destination_itinerary:
            add_candidate(act)

    # 2. Verified attractions from CSV / geo lookup (prioritized for real local grounding)
    verified_attractions = _resolve_verified_attractions(destination)
    attraction_names: List[str] = []
    for attr in verified_attractions:
        name = (attr.get("name") or attr.get("attraction_name") or "").strip() if isinstance(attr, dict) else None
        if name and not any(name.casefold() == existing.casefold() for existing in attraction_names):
            attraction_names.append(name)
            if not any(name.casefold() in c.casefold() for c in candidates):
                cat = (attr.get("category") or "").strip()
                cat_note = f" ({cat})" if cat else ""
                add_candidate(
                    f"Visit {name}{cat_note} in {destination_name} and verify local timings before departure."
                )

    # 3. Destination-grounded clean highlights
    for h in clean_highlights:
        add_candidate(h)

    # 4. Verified fallback activities
    for fb in fallback_activities:
        add_candidate(fb)

    meal_note = (
        f"Enjoy a {food_pref.lower()} lunch at a locally recommended restaurant in {destination_name}."
        if food_pref and food_pref.lower() not in ("no preference", "any", "none")
        else f"Take a relaxed lunch break sampling regional cuisine in {destination_name}."
    )
    transport_note = (
        f"Plan local transfers using {transport_pref.lower()} and confirm timings in advance."
        if transport_pref and transport_pref.lower() not in ("no preference", "any", "none")
        else f"Group nearby stops together to minimize local travel time in {destination_name}."
    )
    style_note = (
        f" Pace the day for a {travel_style.lower()} experience."
        if travel_style else ""
    )

    days: List[Dict[str, Any]] = []

    # Track used attraction indices so days get distinct, non-overlapping attractions
    attraction_lookup = {}
    for attr in verified_attractions:
        if isinstance(attr, dict):
            aname = (attr.get("name") or attr.get("attraction_name") or "").strip()
            if aname:
                attraction_lookup[aname.casefold()] = attr

    attr_cursor = 0

    for index in range(duration_days):
        if day_activities and index < len(day_activities) and day_activities[index]:
            stops = day_activities[index]
            route_meta = optimize_day_route(stops, destination_name=destination_name)
            activity_names = [s.get("name", "Attraction") for s in route_meta["ordered_stops"]]
            activity = ", ".join(activity_names)
            morning_act = activity_names[0]
            afternoon_act = activity_names[1] if len(activity_names) > 1 else f"Explore local surroundings near {morning_act}"
            evening_act = activity_names[2] if len(activity_names) > 2 else f"Evening stroll and dinner in {destination_name}"
        elif attraction_names and attr_cursor < len(attraction_names):
            remaining_days = duration_days - index
            remaining_attrs = len(attraction_names) - attr_cursor
            if remaining_attrs >= remaining_days * 3:
                per_day = 3
            elif remaining_attrs >= remaining_days * 2:
                per_day = 2
            else:
                per_day = 1
            day_spots = attraction_names[attr_cursor : attr_cursor + per_day]
            attr_cursor += per_day

            primary_spot = day_spots[0]
            primary_cat = (attraction_lookup.get(primary_spot.casefold(), {}).get("category") or "").strip()
            cat_suffix = f" ({primary_cat})" if primary_cat else ""
            morning_act = f"Visit {primary_spot}{cat_suffix} in {destination_name} during cooler morning hours (approx. 2.5–3 hrs; verify local timings)."

            if len(day_spots) >= 2:
                sec_spot = day_spots[1]
                sec_cat = (attraction_lookup.get(sec_spot.casefold(), {}).get("category") or "").strip()
                sec_suffix = f" ({sec_cat})" if sec_cat else ""
                afternoon_act = f"Explore {sec_spot}{sec_suffix} and nearby local landmarks in {destination_name} (approx. 2–3 hrs)."
            else:
                afternoon_act = f"Explore local heritage quarters, craft markets, or scenic spots around {primary_spot} in {destination_name} (approx. 2–3 hrs)."

            if len(day_spots) >= 3:
                eve_spot = day_spots[2]
                eve_cat = (attraction_lookup.get(eve_spot.casefold(), {}).get("category") or "").strip()
                eve_suffix = f" ({eve_cat})" if eve_cat else ""
                evening_act = f"Spend the evening at {eve_spot}{eve_suffix}, followed by local dining in {destination_name}."
            else:
                evening_act = (
                    f"Unwind with an evening walk around {destination_name}"
                    + (f" ({destination_state})" if destination_state else "")
                    + " and enjoy regional cuisine."
                )

            activity = f"{morning_act} {meal_note} {afternoon_act} {evening_act}"
            stops = []
            for s_idx, sp in enumerate(day_spots):
                info = attraction_lookup.get(sp.casefold(), {})
                stop_entry: Dict[str, Any] = {"name": sp, "original_index": s_idx}
                if info.get("lat") is not None and info.get("lon") is not None:
                    stop_entry["lat"] = info["lat"]
                    stop_entry["lon"] = info["lon"]
                stops.append(stop_entry)
            route_meta = optimize_day_route(stops, destination_name=destination_name)
        else:
            if destination_itinerary and index < len(destination_itinerary):
                activity = destination_itinerary[index]
            elif index < len(candidates):
                activity = candidates[index]
            elif candidates:
                base = candidates[index % len(candidates)]
                activity = f"Enjoy additional leisure and exploration in {destination_name}: {base}"
            else:
                activity = f"Explore {destination_name} at your own pace."

            morning_act = activity
            afternoon_act = f"Continue exploring verified local markets, viewpoints, or cultural spots in {destination_name} (approx. 2–3 hrs)."
            evening_act = f"Relax in the evening and enjoy local cuisine in {destination_name}."
            stops = [{"name": activity, "original_index": 0}]
            route_meta = optimize_day_route(stops, destination_name=destination_name)

        day_tip = f"{transport_note}{style_note}".strip()
        days.append({
            "day": index + 1,
            "title": f"Day {index + 1} in {destination_name}",
            "summary": f"Day {index + 1} in {destination_name}: {activity}",
            "morning": {
                "time": "08:30 AM – 12:00 PM",
                "duration": "3 hrs",
                "activity": morning_act,
            },
            "lunch_break": {
                "time": "12:30 PM – 01:30 PM",
                "duration": "1 hr",
                "suggestion": meal_note,
            },
            "afternoon": {
                "time": "02:00 PM – 05:00 PM",
                "duration": "3 hrs",
                "activity": afternoon_act,
            },
            "evening": {
                "time": "05:30 PM – 08:00 PM",
                "duration": "2.5 hrs",
                "activity": evening_act,
            },
            "travel_tip": day_tip,
            "activities": [s.get("name", activity) for s in route_meta["ordered_stops"]],
            "route": route_meta,
        })

    return days

def itinerary_with_package(
    destination_name: str,
    duration_days: int,
    package: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Build a day-wise itinerary that reflects the package's actual destination,
    duration, inclusions, and activities. Falls back gracefully when package
    data is sparse. Never invents inclusions or attractions not listed.
    """
    package_days = max(
        1,
        min(int(package.get("duration_days") or duration_days or 3), 30),
    )
    inclusions = [s.strip() for s in (package.get("amenities") or []) if s and str(s).strip()]
    title = str(package.get("title") or "your travel package").strip()
    partner = str(package.get("partner_name") or "").strip()
    category = str(package.get("category") or "").strip()
    description = str(package.get("description") or "").strip()

    def _day_summary_heuristic(day_num: int) -> str:
        if day_num == 1:
            partner_suffix = f" with {partner}" if partner else ""
            desc_hint = f" {description[:120].rstrip('.')}" + "." if description else ""
            return (
                f"Day 1: Arrive at {destination_name} and begin '{title}'{partner_suffix}.{desc_hint}"
            ).strip()
        if inclusions:
            inclusion_idx = (day_num - 2) % len(inclusions)
            inclusion = inclusions[inclusion_idx]
            return (
                f"Day {day_num} at {destination_name}: {inclusion.capitalize()} "
                f"\u2014 included in '{title}'."
            )
        if category:
            cat_label = category.replace("_", " ").lower()
            return f"Day {day_num} at {destination_name}: Explore {cat_label} activities as part of '{title}'."
        return (
            f"Day {day_num} at {destination_name}: Continue the '{title}' itinerary "
            "(full schedule confirmed by the tour provider)."
        )

    # Attempt LLM enrichment only when we have genuine package data to work with
    llm_days: Optional[List[str]] = None
    if inclusions and len(inclusions) >= 2 and package_days >= 2:
        inclusions_str = ", ".join(inclusions[:8])
        prompt = (
            f"Create a {package_days}-day travel itinerary for the package titled '{title}' "
            f"at {destination_name}."
            + (f" Provider: {partner}." if partner else "")
            + (f" Category: {category}." if category else "")
            + f" Confirmed inclusions: {inclusions_str}."
            + (f" Package description: {description[:200]}." if description else "")
            + " Write one concise summary sentence per day (Day 1, Day 2, ...) using ONLY the "
            "provided inclusions and destination. Do NOT invent attractions, prices, or services "
            "not listed. Return only the day summaries, one per line, starting with 'Day N:'."
        )
        try:
            raw = chat_completion(
                [{"role": "user", "content": prompt}],
                json_mode=False,
                temperature=0.2,
                max_tokens=400,
            )
            lines = [l.strip() for l in raw.splitlines() if l.strip() and "Day" in l]
            if len(lines) >= package_days:
                llm_days = lines[:package_days]
        except Exception:
            pass  # Fall through to heuristic construction

    days = []
    for day_num in range(1, package_days + 1):
        if llm_days and day_num <= len(llm_days):
            summary = llm_days[day_num - 1]
        else:
            summary = _day_summary_heuristic(day_num)

        route_meta = optimize_day_route([{"name": summary}], destination_name=destination_name)
        days.append({
            "day": day_num,
            "summary": summary,
            "activities": [summary],
            "route": route_meta,
        })

    return days

def refresh_hotel_and_package_recommendations(
    db: Session,
    destination_id: int,
    slots: Dict[str, Any],
):
    hotels = recommend_hotels(db, destination_id, slots)
    packages = recommend_packages(db, destination_id, slots)

    if not should_recommend_packages(slots, packages):
        packages = []

    return hotels, packages

def regenerate_itinerary(
    db: Session,
    destination_id: int,
    duration_days: int,
    slots: Dict[str, Any],
) -> List[Dict[str, Any]]:
    destination = (
        db.query(Destination)
        .filter(Destination.id == destination_id)
        .first()
    )

    if not destination:
        return []

    query = " ".join([
        destination.name,
        slots.get("travel_style") or "",
        slots.get("interests") or "",
    ]).strip()

    try:
        rag = query_knowledge_base(
            query,
            destination_name=destination.name,
            state=getattr(destination, "state", None),
            destination_id=getattr(destination, "csv_destination_id", None) or str(destination.id),
        )
    except Exception:
        rag = {}

    highlights = top_highlights_from_rag(
        rag,
        max_items=min(max(1, duration_days), 5),
        destination_name=destination.name,
        state=getattr(destination, "state", "") or "",
        destination_id=getattr(destination, "csv_destination_id", None) or str(destination.id),
        db=db,
    )
    highlights = _filter_foreign_destination_highlights(
        destination.name,
        highlights,
        [],
    )

    return _day_wise_itinerary(destination, duration_days, highlights, slots=slots)

def generate_plan(
    db: Session,
    slots: Dict[str, Any],
    source_coords: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    duration_days = max(1, min(int(slots.get("duration_days") or 3), 30))
    travelers = max(1, int(slots.get("travelers") or 1))

    destinations = _find_ml_candidate_destinations(db, slots)
    primary = destinations[0] if destinations else None

    query_parts = [
        primary.name if primary else "",
        slots.get("travel_style") or "",
        slots.get("interests") or "",
    ]
    rag_query = " ".join(part for part in query_parts if part).strip() or "travel"

    try:
        rag = query_knowledge_base(
            rag_query,
            destination_name=primary.name if primary else None,
            state=getattr(primary, "state", None) if primary else None,
            destination_id=(getattr(primary, "csv_destination_id", None) or str(primary.id)) if primary else None,
        )
    except Exception:
        rag = {}

    highlights = []

    if primary:
        highlights = top_highlights_from_rag(
            rag,
            max_items=min(duration_days, 5),
            destination_name=primary.name,
            state=getattr(primary, "state", "") or "",
            destination_id=getattr(primary, "csv_destination_id", None) or str(primary.id),
            db=db,
        )
        highlights = _filter_foreign_destination_highlights(
            primary.name,
            highlights,
            [d.name for d in destinations],
        )

    destination_blocks = []

    for destination in destinations:
        lat, lon = resolve_and_persist_coordinates(db, destination)

        try:
            weather = (
                cached_weather(lat, lon)
                if lat is not None and lon is not None
                else None
            )
        except Exception:
            weather = None

        candidate_packages = recommend_packages(db, destination.id, slots)
        recommended_packages = (
            candidate_packages
            if should_recommend_packages(slots, candidate_packages)
            else []
        )
        dest_hotels = recommend_hotels(db, destination.id, slots)
        dest_budget_est = allocate_budget(
            db,
            slots,
            duration_days,
            travelers,
            destination_id=destination.id,
        )
        dest_total = float(dest_budget_est.get("estimated_total") or 0.0)
        dest_target = float(dest_budget_est.get("total_budget") or 0.0)
        dest_affordability = {
            "estimated_total": round(dest_total),
            "total_budget": round(dest_target),
            "remaining_budget": round(dest_target - dest_total),
            "shortfall": max(0, round(dest_total - dest_target)),
            "feasible": dest_total <= dest_target,
            "status": dest_budget_est.get("status"),
        }

        from app.utils.image_resolver import resolve_destination_image
        thumb = destination.thumbnail_url
        if not thumb:
            thumb = resolve_destination_image(destination.id, getattr(destination, "csv_destination_id", None))

        match_idx = len(destination_blocks)
        match_label = "Top Match" if match_idx == 0 else ("Great Match" if match_idx == 1 else "Recommended Match")

        destination_blocks.append({
            "id": destination.id,
            "name": destination.name,
            "country": destination.country or "India",
            "state": getattr(destination, "state", None),
            "latitude": lat,
            "longitude": lon,
            "category": getattr(destination, "category", None),
            "description": destination.description,
            "thumbnail_url": thumb,
            "avg_rating": destination.avg_rating,
            "average_budget": getattr(destination, "average_budget", None),
            "ideal_duration": getattr(destination, "ideal_duration", None),
            "match_label": match_label,
            "affordability": dest_affordability,
            "explanation": _llm_explanation(destination, slots),
            "weather": weather,
            "recommended_hotels": dest_hotels,
            "recommended_packages": recommended_packages,
        })

    itinerary = (
        _day_wise_itinerary(primary, duration_days, highlights, slots=slots)
        if primary else []
    )

    nearby_attractions = []
    if primary:
        p_lat = primary.lat
        p_lon = primary.lon
        if p_lat is None or p_lon is None:
            guessed = guess_coordinates(primary.name)
            if guessed:
                p_lat, p_lon = guessed

        if p_lat is not None and p_lon is not None:
            try:
                nearby_attractions = get_nearby_attractions(p_lat, p_lon) or []
            except Exception as exc:
                print(f"[Attractions] Lookup failed: {exc}")
                nearby_attractions = []

    route = None
    if primary and source_coords:
        source_lat = source_coords.get("lat")
        source_lon = source_coords.get("lon")

        dest_lat = primary.lat
        dest_lon = primary.lon

        if dest_lat is None or dest_lon is None:
            try:
                guessed = guess_coordinates(primary.name)
                if guessed:
                    dest_lat, dest_lon = guessed
            except Exception:
                dest_lat, dest_lon = None, None

        if (
            source_lat is not None
            and source_lon is not None
            and dest_lat is not None
            and dest_lon is not None
        ):
            try:
                route = get_route_osrm(
                    source_lat,
                    source_lon,
                    dest_lat,
                    dest_lon,
                )
            except Exception:
                route = None

    climate_hint = (
        _climate_hint_from_tags(primary.tags)
        if primary else "temperate"
    )
    activities = [
        item.strip()
        for item in (slots.get("interests") or "").split(",")
        if item.strip()
    ]
    packing_list = generate_packing(
        climate_hint,
        duration_days,
        activities,
    )

    budget = allocate_budget(
        db,
        slots,
        duration_days,
        travelers,
        destination_id=primary.id if primary else None,
        selected_hotel=(destination_blocks[0].get('selected_hotel') if destination_blocks else None),
        selected_package=(destination_blocks[0].get('selected_package') if destination_blocks else None),
    )

    budget_feasibility_notice = None
    if budget.get("status") == "Over Budget":
        shortfall = abs(int(budget.get("remaining_budget") or 0))
        min_est = int(budget.get("estimated_total") or 0)
        feasible_alts = [
            d.get("name") for d in destination_blocks[1:]
            if (d.get("affordability") or {}).get("feasible")
        ]
        if feasible_alts:
            budget_feasibility_notice = (
                f"{primary.name if primary else 'Selected destination'} exceeds your ₹{int(budget.get('total_budget') or 0):,} budget by ₹{shortfall:,}. "
                f"Affordable compatible alternative(s): {', '.join(feasible_alts)}."
            )
        else:
            budget_feasibility_notice = (
                f"No compatible destination fits within ₹{int(budget.get('total_budget') or 0):,} for {travelers} travelers over {duration_days} days "
                f"(lowest estimated total is ₹{min_est:,}, shortfall ₹{shortfall:,}). "
                "Consider reducing trip duration, reducing travelers, choosing shared/budget accommodation, or increasing the budget."
            )
        budget.setdefault("compatibility_warnings", []).append(budget_feasibility_notice)

    tips = _llm_travel_tips(
        [primary.name] if primary else ["your destination"],
        slots,
    )
    available_day_dists = [
        d.get("route", {}).get("total_distance_km")
        for d in itinerary
        if d.get("route", {}).get("distance_available")
    ]
    itinerary_dist_available = len(available_day_dists) > 0
    total_itinerary_km = round(sum(float(x or 0.0) for x in available_day_dists), 2) if itinerary_dist_available else None
    itinerary_route_summary = {
        "total_itinerary_distance_km": total_itinerary_km,
        "distance_available": itinerary_dist_available,
        "distance_type": "straight_line_haversine_estimate" if itinerary_dist_available else "unavailable",
        "distance_display": (
            f"~{total_itinerary_km:.2f} km (straight-line estimate across {len(available_day_dists)} mapped day(s))"
            if itinerary_dist_available
            else "Unavailable (insufficient verified stop coordinates)"
        ),
        "distance_as_proxy": True,
        "algorithm": "Nearest-Neighbor with 2-opt local search (heuristic, not globally optimal)",
        "notes": "Haversine straight-line distance is a proxy only, not actual road network distance. Computed per day with destination and day isolation.",
    }

    primary_block = destination_blocks[0] if destination_blocks else None
    selected_destination = (
        {
            "destination_id": primary.id,
            "csv_destination_id": getattr(primary, "csv_destination_id", None),
            "destination_name": primary.name,
            "state": getattr(primary, "state", None),
            "country": primary.country or "India",
            "latitude": primary_block.get("latitude") if primary_block else primary.lat,
            "longitude": primary_block.get("longitude") if primary_block else primary.lon,
            "category": getattr(primary, "category", None),
        }
        if primary else None
    )

    return {
        "selected_destination": selected_destination,
        "trip_overview": {
            "origin": slots.get("origin"),
            "budget": slots.get("budget"),
            "travelers": travelers,
            "duration_days": duration_days,
            "travel_style": slots.get("travel_style"),
            "interests": slots.get("interests"),
            "primary_destination": primary.name if primary else None,
            "primary_destination_id": primary.id if primary else None,
            "primary_state": getattr(primary, "state", None) if primary else None,
        },
        "destinations": destination_blocks,
        "day_wise_itinerary": itinerary,
        "budget": budget,
        "budget_feasibility_notice": budget_feasibility_notice,
        "packing_list": packing_list,
        "nearby_attractions": nearby_attractions,
        "route": route,
        "travel_tips": tips,
        "slots_used": slots,
        "itinerary_route_summary": itinerary_route_summary,
    }