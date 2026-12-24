# app/services/budget_tiers.py
"""
Single source of truth for mapping a free-text budget slot value to one of
the platform's three price tiers (low/medium/luxury). Split out from
budget_optimizer.py so hotel_recommender.py and package_recommender.py can
both depend on it without an import cycle (budget_optimizer also depends on
the recommenders to find a default listing to price against).
"""
import re
from typing import Optional

TIER_DAILY_PER_PERSON = {"low": 2000, "medium": 4500, "luxury": 9000}

_TIER_ALIASES = {
    "low": "low", "affordable": "low", "budget": "low", "cheap": "low",
    "luxury": "luxury", "expensive": "luxury", "high": "luxury", "premium": "luxury",
}


def budget_tier(
    budget_label: Optional[str],
    duration_days: Optional[int] = None,
    travelers: Optional[int] = None,
) -> str:
    key = (str(budget_label) if budget_label is not None else "medium").lower().strip()
    if key in _TIER_ALIASES:
        return _TIER_ALIASES[key]
    if key in TIER_DAILY_PER_PERSON:
        return key

    # Parse numeric budgets (e.g. "15000", "₹15,000", "15k") when possible
    cleaned = key.replace("rs.", "").replace("rs", "").replace("inr", "").replace("₹", "").replace(",", "").strip()
    match = re.search(r"(\d+(?:\.\d+)?)\s*(k)?", cleaned)
    if match:
        try:
            amount = float(match.group(1))
            if match.group(2):
                amount *= 1000
            if amount >= 1000:
                days = max(1, int(duration_days or 3))
                ppl = max(1, int(travelers or 1))
                daily_per_person = amount / (days * ppl)
                if daily_per_person < 2500:
                    return "low"
                if daily_per_person > 7000:
                    return "luxury"
                return "medium"
        except (TypeError, ValueError):
            pass

    return "medium"
