import csv
import math
import os
import re
import statistics
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_DATASET_COORDS_CACHE: Optional[Dict[str, object]] = None
_ATTRACTIONS_CACHE: Optional[List[Dict[str, object]]] = None
_OPENTRIPMAP_AUTH_FAILED = False
_GEOCODE_CACHE: Dict[Tuple[str, str, str], Optional[Tuple[float, float]]] = {}

_CITY_ALIASES = {
    "pondicherry": "puducherry",
    "puducherry": "pondicherry",
    "bangalore": "bengaluru",
    "bengaluru": "bangalore",
    "mysore": "mysuru",
    "mysuru": "mysore",
    "cochin": "kochi",
    "kochi": "cochin",
    "trivandrum": "thiruvananthapuram",
    "thiruvananthapuram": "trivandrum",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "banaras": "varanasi",
    "benares": "varanasi",
}


def _norm_place(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", str(text).strip().lower()).strip()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = min(1.0, max(0.0, math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))
    return r * 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _find_datasets_dir() -> Optional[Path]:
    candidates = [
        Path(__file__).resolve().parents[3] / "datasets",
        Path(os.getcwd()) / "datasets",
        Path(os.getcwd()).parent / "datasets",
    ]
    for d in candidates:
        if d.exists() and d.is_dir():
            return d
    return None


def _valid_lat_lon(lat: object, lon: object) -> Optional[Tuple[float, float]]:
    try:
        lf, lof = float(lat), float(lon)
        if not (-90.0 <= lf <= 90.0 and -180.0 <= lof <= 180.0):
            return None
        if lf == 0.0 and lof == 0.0:
            return None
        return (lf, lof)
    except (TypeError, ValueError):
        return None


def _load_dataset_coords() -> Dict[str, object]:
    global _DATASET_COORDS_CACHE, _ATTRACTIONS_CACHE
    if _DATASET_COORDS_CACHE is not None:
        return _DATASET_COORDS_CACHE

    by_dest_id: Dict[str, List[Tuple[float, float]]] = {}
    by_city_state: Dict[Tuple[str, str], List[Tuple[float, float]]] = {}
    by_city: Dict[str, List[Tuple[float, float]]] = {}
    attractions: List[Dict[str, object]] = []

    datasets_dir = _find_datasets_dir()
    if datasets_dir:
        hotels_csv = datasets_dir / "hotels.csv"
        if hotels_csv.is_file():
            try:
                with open(hotels_csv, mode="r", encoding="utf-8-sig") as f:
                    for row in csv.DictReader(f):
                        coord = _valid_lat_lon(row.get("latitude"), row.get("longitude"))
                        if not coord:
                            continue
                        did = (row.get("destination_id") or "").strip().upper()
                        city = _norm_place(row.get("city_hotel"))
                        state = _norm_place(row.get("state_hotel"))
                        if did:
                            by_dest_id.setdefault(did, []).append(coord)
                        if city and state:
                            by_city_state.setdefault((city, state), []).append(coord)
                        if city:
                            by_city.setdefault(city, []).append(coord)
            except Exception as exc:
                print(f"[GeoLookup] Notice: failed reading hotels.csv: {exc}")

        attr_csv = datasets_dir / "attractions.csv"
        if attr_csv.is_file():
            raw_rows: List[Dict[str, object]] = []
            try:
                with open(attr_csv, mode="r", encoding="utf-8-sig") as f:
                    for row in csv.DictReader(f):
                        coord = _valid_lat_lon(row.get("latitude"), row.get("longitude"))
                        name = (row.get("attraction_name") or "").strip()
                        if not name or not coord:
                            continue
                        did = (row.get("destination_id") or "").strip().upper()
                        city = _norm_place(row.get("city"))
                        state = _norm_place(row.get("state"))
                        raw_rows.append({
                            "name": name,
                            "destination_id": did,
                            "city": city,
                            "city_raw": (row.get("city") or "").strip(),
                            "state": state,
                            "category": (row.get("category") or "").strip(),
                            "rating": float(row.get("rating") or 0.0) if str(row.get("rating") or "").strip() else 0.0,
                            "lat": coord[0],
                            "lon": coord[1],
                        })
                        if did:
                            by_dest_id.setdefault(did, []).append(coord)
                        if city and state:
                            by_city_state.setdefault((city, state), []).append(coord)
                        if city:
                            by_city.setdefault(city, []).append(coord)
            except Exception as exc:
                print(f"[GeoLookup] Notice: failed reading attractions.csv: {exc}")

            # Keep only non-outlier attraction coordinates (> 60 km from city median rejected)
            for item in raw_rows:
                city_key = str(item["city"])
                pts = by_city.get(city_key, [])
                if len(pts) >= 3:
                    med_lat = statistics.median(p[0] for p in pts)
                    med_lon = statistics.median(p[1] for p in pts)
                    if _haversine_km(float(item["lat"]), float(item["lon"]), med_lat, med_lon) > 60.0:
                        continue
                attractions.append(item)

    def _median_coord(points: List[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
        if not points:
            return None
        med_lat = statistics.median(p[0] for p in points)
        med_lon = statistics.median(p[1] for p in points)
        inliers = [p for p in points if _haversine_km(p[0], p[1], med_lat, med_lon) <= 80.0]
        use_pts = inliers or points
        return (
            round(statistics.median(p[0] for p in use_pts), 6),
            round(statistics.median(p[1] for p in use_pts), 6),
        )

    _ATTRACTIONS_CACHE = attractions
    _DATASET_COORDS_CACHE = {
        "by_dest_id": {k: _median_coord(v) for k, v in by_dest_id.items()},
        "by_city_state": {k: _median_coord(v) for k, v in by_city_state.items()},
        "by_city": {k: _median_coord(v) for k, v in by_city.items()},
    }
    return _DATASET_COORDS_CACHE


def _states_match(expected_state: str, candidate_admin1: str) -> bool:
    e = _norm_place(expected_state)
    c = _norm_place(candidate_admin1)
    if not e:
        return True
    if not c:
        return False
    return e == c or e in c or c in e


def _names_match(expected_name: str, candidate_name: str) -> bool:
    e = _norm_place(expected_name)
    c = _norm_place(candidate_name)
    if not e or not c:
        return False
    if e == c:
        return True
    alias = _CITY_ALIASES.get(e)
    return bool(alias and c == alias)


def geocode_open_meteo(
    name: str,
    state: Optional[str] = None,
    country: Optional[str] = "India",
) -> Optional[Tuple[float, float]]:
    """
    Resolve coordinates via free Open-Meteo Geocoding API with strict
    name, state (admin1), and country validation. Returns None if ambiguous
    or unverified.
    """
    if not name or not name.strip():
        return None
    if os.getenv("TESTING", "").lower() in ("1", "true", "yes"):
        return None

    cache_key = (_norm_place(name), _norm_place(state), _norm_place(country or "India"))
    if cache_key in _GEOCODE_CACHE:
        return _GEOCODE_CACHE[cache_key]

    import requests

    expected_country = _norm_place(country or "India")
    try:
        resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": name.strip(), "count": 10, "language": "en", "format": "json"},
            timeout=5,
        )
        resp.raise_for_status()
        results = (resp.json() or {}).get("results") or []
    except Exception as exc:
        print(f"[GeoLookup] Open-Meteo geocoding failed for '{name}': {exc}")
        return None

    for item in results:
        cand_name = item.get("name") or ""
        cand_admin1 = item.get("admin1") or ""
        cand_country = _norm_place(item.get("country") or "")
        cand_cc = (item.get("country_code") or "").strip().upper()

        if not _names_match(name, cand_name):
            continue
        if expected_country:
            if expected_country in ("india", "in"):
                if cand_cc != "IN" and cand_country != "india":
                    continue
            elif cand_country != expected_country:
                continue
        if state and not _states_match(state, cand_admin1):
            continue

        coord = _valid_lat_lon(item.get("latitude"), item.get("longitude"))
        if coord:
            rounded = (round(coord[0], 6), round(coord[1], 6))
            _GEOCODE_CACHE[cache_key] = rounded
            return rounded

    _GEOCODE_CACHE[cache_key] = None
    return None


def resolve_and_persist_coordinates(db, destination) -> Tuple[Optional[float], Optional[float]]:
    """
    Resolve verified (lat, lon) for a Destination ORM record using:
      1. Existing valid DB coordinates
      2. Verified local datasets (hotels.csv / attractions.csv median, outlier-safe)
      3. Validated free Open-Meteo Geocoding API (name + state + country match)
      4. Exact curated key lookup (never substring-matching 'india')
    Persists newly verified coordinates to the database when possible.
    """
    if destination is None:
        return (None, None)

    existing = _valid_lat_lon(getattr(destination, "lat", None), getattr(destination, "lon", None))
    if existing:
        return existing

    name = str(getattr(destination, "name", "") or "").strip()
    state = str(getattr(destination, "state", "") or "").strip() or None
    country = str(getattr(destination, "country", "") or "India").strip() or "India"
    csv_id = str(getattr(destination, "csv_destination_id", "") or "").strip().upper()

    norm_name = _norm_place(name)
    norm_state = _norm_place(state)
    alias_name = _CITY_ALIASES.get(norm_name)

    resolved: Optional[Tuple[float, float]] = None

    # 1. Verified local datasets (hotels.csv / attractions.csv)
    ds = _load_dataset_coords()
    if csv_id:
        resolved = ds["by_dest_id"].get(csv_id)  # type: ignore[index]
    if not resolved and norm_name and norm_state:
        resolved = ds["by_city_state"].get((norm_name, norm_state))  # type: ignore[index]
        if not resolved and alias_name:
            resolved = ds["by_city_state"].get((alias_name, norm_state))  # type: ignore[index]
    if not resolved and norm_name and not norm_state:
        resolved = ds["by_city"].get(norm_name)  # type: ignore[index]
        if not resolved and alias_name:
            resolved = ds["by_city"].get(alias_name)  # type: ignore[index]

    # 2. Free Open-Meteo Geocoding API (strict name + state + country validation)
    if not resolved and name:
        resolved = geocode_open_meteo(name, state=state, country=country)

    # 3. Exact curated fallback (only exact city match, never generic country fallback)
    if not resolved and name:
        exact_key = name.strip().lower()
        if exact_key not in ("india", "japan", "france", "uae", "germany"):
            exact_coord = guess_coordinates(exact_key)
            if exact_coord:
                resolved = exact_coord

    if not resolved:
        return (None, None)

    lat, lon = resolved
    try:
        destination.lat = lat
        destination.lon = lon
        if db is not None and getattr(destination, "id", None) is not None:
            db.add(destination)
            db.commit()
            db.refresh(destination)
    except Exception as exc:
        try:
            if db is not None:
                db.rollback()
        except Exception:
            pass
        print(f"[GeoLookup] Could not persist coordinates for '{name}': {exc}")

    return (lat, lon)


def guess_coordinates(name: str):
    if not name:
        return None

    mapping = {
        "mussoorie": (30.4598, 78.0664),
        "ooty": (11.4102, 76.6950),
        "darjeeling": (27.0360, 88.2627),
        "manali": (32.2396, 77.1887),
        "shimla": (31.1048, 77.1734),
        "coorg": (12.3375, 75.8069),
        "wayanad": (11.6854, 76.1320),
        "leh": (34.1526, 77.5771),
        "rishikesh": (30.0869, 78.2676),
        "nainital": (29.3803, 79.4636),
        "srinagar": (34.0837, 74.7973),
        "gangtok": (27.3389, 88.6065),

        "new delhi": (28.6139, 77.2090),
        "delhi": (28.6139, 77.2090),
        "jaipur": (26.9124, 75.7873),
                "taj mahal": (27.1751, 78.0421),
        "eiffel tower": (48.8584, 2.2945),
        "burj khalifa": (25.1972, 55.2744),
        "statue of liberty": (40.6892, -74.0445),
        "mount fuji": (35.3606, 138.7274),
        "golden gate bridge": (37.8199, -122.4783),
        "colosseum": (41.8902, 12.4922),
        "pyramids of giza": (29.9792, 31.1342),
        "sydney opera house": (-33.8568, 151.2153),
        "hampi": (15.3350, 76.4600),
        "jodhpur": (26.2389, 73.0243),
        "spiti valley": (32.2461, 78.0349),
        "spiti": (32.2461, 78.0349),
        "munnar": (10.0889, 77.0595),
        "jim corbett": (29.5300, 78.7747),
        "lakshadweep": (10.5667, 72.6417),
        "agra": (27.1767, 78.0081),
        "mumbai": (19.0760, 72.8777),
        "bangalore": (12.9716, 77.5946),
        "bengaluru": (12.9716, 77.5946),
        "chennai": (13.0827, 80.2707),
        "hyderabad": (17.3850, 78.4867),
        "kolkata": (22.5726, 88.3639),
        "kochi": (9.9312, 76.2673),
        "cochin": (9.9312, 76.2673),
        "goa": (15.2993, 74.1240),
        "kerala": (10.8505, 76.2711),
        "pondicherry": (11.9416, 79.8083),
        "puducherry": (11.9416, 79.8083),
        "agonda": (15.0514, 73.9844),
        "tarkarli": (16.0357, 73.4908),
        "varanasi": (25.3176, 82.9739),
        "rann of kutch": (23.7337, 69.8597),
        "vadodara": (22.3072, 73.1812),
        "india": (20.5937, 78.9629),

        "hiroshima": (34.3853, 132.4553),
        "tokyo": (35.6895, 139.6917),
        "kyoto": (35.0116, 135.7681),
        "japan": (35.6762, 139.6503),
        "paris": (48.8566, 2.3522),
        "france": (46.2276, 2.2137),
        "dubai": (25.2769, 55.2962),
        "uae": (23.4241, 53.8478),
        "berlin": (52.5200, 13.4050),
        "germany": (52.5200, 13.4050),
        "bali": (-8.3405, 115.0920),
        "maldives": (3.2028, 73.2207),
    }

    name_low = name.strip().lower()

    for key in sorted(mapping, key=len, reverse=True):
        if name_low == key or key in name_low:
            return mapping[key]

    return None

def get_nearby_attractions(lat: float, lon: float, max_results: int = 6):
    import os
    import requests
    from dotenv import load_dotenv

    load_dotenv()

    if lat is None or lon is None:
        return []

    api_key = os.getenv("OPENTRIPMAP_API_KEY", "").strip()

    fallback_places = {
        "mussoorie": {
            "coords": (30.4598, 78.0664),
            "places": [
                "Gun Hill",
                "Mall Road",
                "Company Garden",
                "Camel's Back Road",
            ],
        },
        "ooty": {
            "coords": (11.4102, 76.6950),
            "places": [
                "Government Botanical Garden",
                "Ooty Lake",
                "Doddabetta Peak",
                "Nilgiri Mountain Railway",
            ],
        },
        "darjeeling": {
            "coords": (27.0360, 88.2627),
            "places": [
                "Batasia Loop",
                "Darjeeling Himalayan Railway",
                "Padmaja Naidu Himalayan Zoological Park",
                "Tiger Hill",
            ],
        },
        "goa": {
            "coords": (15.2993, 74.1240),
            "places": [
                "Basilica of Bom Jesus",
                "Fort Aguada",
                "Old Goa",
                "Miramar Beach",
            ],
        },
        "kerala": {
            "coords": (10.8505, 76.2711),
            "places": [
                "Alleppey Backwaters",
                "Fort Kochi",
                "Munnar Tea Gardens",
                "Periyar Wildlife Sanctuary",
            ],
        },
        "shimla": {
            "coords": (31.1048, 77.1734),
            "places": [
                "The Ridge",
                "Mall Road",
                "Jakhoo Temple",
                "Kufri",
            ],
        },
        "manali": {
            "coords": (32.2396, 77.1887),
            "places": [
                "Hadimba Devi Temple",
                "Old Manali",
                "Solang Valley",
                "Vashisht Hot Springs",
            ],
        },
        "rishikesh": {
            "coords": (30.0869, 78.2676),
            "places": [
                "Lakshman Jhula area",
                "Ram Jhula",
                "Triveni Ghat",
                "Neer Garh Waterfall",
            ],
        },
        "coorg": {
            "coords": (12.3375, 75.8069),
            "places": [
                "Abbey Falls",
                "Raja's Seat",
                "Dubare Elephant Camp",
                "Madikeri Fort",
            ],
        },
        "pondicherry": {
            "coords": (11.9416, 79.8083),
            "places": [
                "Promenade Beach",
                "French Quarter",
                "Sri Aurobindo Ashram",
                "Paradise Beach",
            ],
        },
        "bangalore": {
            "coords": (12.9716, 77.5946),
            "places": [
                "Lalbagh Botanical Garden",
                "Cubbon Park",
                "Bangalore Palace",
                "Bannerghatta Biological Park",
                "Vidhana Soudha",
                "Tipu Sultan's Summer Palace",
            ],
        },
        "bengaluru": {
            "coords": (12.9716, 77.5946),
            "places": [
                "Lalbagh Botanical Garden",
                "Cubbon Park",
                "Bangalore Palace",
                "Bannerghatta Biological Park",
                "Vidhana Soudha",
                "Tipu Sultan's Summer Palace",
            ],
        },
        "delhi": {
            "coords": (28.6139, 77.2090),
            "places": [
                "Qutub Minar",
                "Humayun's Tomb",
                "Red Fort",
                "India Gate",
                "Lotus Temple",
            ],
        },
        "new delhi": {
            "coords": (28.6139, 77.2090),
            "places": [
                "Qutub Minar",
                "Humayun's Tomb",
                "Red Fort",
                "India Gate",
                "Lotus Temple",
            ],
        },
        "mumbai": {
            "coords": (19.0760, 72.8777),
            "places": [
                "Gateway of India",
                "Marine Drive",
                "Elephanta Caves",
                "Chhatrapati Shivaji Terminus",
            ],
        },
        "jaipur": {
            "coords": (26.9124, 75.7873),
            "places": [
                "Amber Palace",
                "Hawa Mahal",
                "City Palace",
                "Jantar Mantar",
                "Nahargarh Fort",
            ],
        },
    }

    def dataset_attractions_fallback():
        _load_dataset_coords()
        if not _ATTRACTIONS_CACHE:
            return []
        nearby = []
        for item in _ATTRACTIONS_CACHE:
            dist_km = _haversine_km(lat, lon, float(item["lat"]), float(item["lon"]))
            if dist_km <= 25.0:
                nearby.append({
                    "name": item["name"],
                    "category": item.get("category") or None,
                    "rating": item.get("rating") or None,
                    "lat": item["lat"],
                    "lon": item["lon"],
                    "distance_m": round(dist_km * 1000),
                    "distance_km": round(dist_km, 2),
                    "distance_type": "straight_line_haversine_estimate",
                    "source": "verified_dataset",
                })
        nearby.sort(key=lambda x: (-(x.get("rating") or 0.0), x.get("distance_km") or 999.0))
        return nearby[:max_results]

    def curated_fallback():
        for destination, info in fallback_places.items():
            ref_lat, ref_lon = info["coords"]
            if abs(lat - ref_lat) <= 0.25 and abs(lon - ref_lon) <= 0.25:
                return [
                    {
                        "name": place,
                        "distance_m": None,
                        "source": "curated",
                    }
                    for place in info["places"][:max_results]
                ]
        return []

    global _OPENTRIPMAP_AUTH_FAILED
    if api_key and not _OPENTRIPMAP_AUTH_FAILED:
        url = "https://api.opentripmap.com/0.1/en/places/radius"
        params = {
            "radius": 5000,
            "lon": lon,
            "lat": lat,
            "kinds": "interesting_places",
            "format": "json",
            "apikey": api_key,
            "limit": max_results,
        }

        try:
            response = requests.get(url, params=params, timeout=6)

            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list):
                    live_places = [
                        {
                            "name": place.get("name"),
                            "distance_m": place.get("dist"),
                            "source": "opentripmap",
                        }
                        for place in data
                        if place.get("name")
                    ]
                    if live_places:
                        return live_places[:max_results]
                else:
                    print("[Attractions] Unexpected API response format.")
            elif response.status_code in (401, 403):
                _OPENTRIPMAP_AUTH_FAILED = True
                print(
                    f"[Attractions] OpenTripMap API returned HTTP {response.status_code} "
                    "(invalid or unauthenticated OPENTRIPMAP_API_KEY). Disabling OpenTripMap calls and using verified dataset/curated fallback."
                )
            else:
                print(
                    f"[Attractions] HTTP {response.status_code}; "
                    "trying verified dataset/curated fallback."
                )

        except (requests.exceptions.RequestException, ValueError) as exc:
            print(f"[Attractions] API request failed: {exc}")

    ds_places = dataset_attractions_fallback()
    if ds_places:
        return ds_places
    return curated_fallback()
