from pathlib import Path
import logging
import sys
from typing import Dict, List, Optional

# Lazy-loaded heavyweight ML dependencies (imported on first use so app.main
# imports quickly during tests and lightweight endpoints).
joblib = None
np = None
pd = None


def _ensure_ml_libs():
    global joblib, np, pd
    if joblib is None:
        import joblib as _joblib
        joblib = _joblib
    if np is None:
        import numpy as _np
        np = _np
    if pd is None:
        import pandas as _pd
        pd = _pd

logger = logging.getLogger(__name__)

SERVICE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SERVICE_DIR.parents[1]
PROJECT_DIR = BACKEND_DIR.parent

ML_DIR = PROJECT_DIR / "datasets" / "ml"

MODEL_PATH = ML_DIR / "travelmate_recommender_final.pkl"
FEATURES_PATH = ML_DIR / "destination_features.csv"

if not ML_DIR.joinpath("recommendation_features.py").is_file():
    raise FileNotFoundError(
        f"recommendation_features.py not found in {ML_DIR}"
    )

if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))


# ---------------------------------------------------------------------------
# Startup validation — surface actionable errors early
# ---------------------------------------------------------------------------
_cached_model = None
_cached_destinations = None
_cached_feature_names = None


def validate_ml_artifacts() -> bool:
    """Validate that all required ML artifacts are present and loadable.

    Returns True when everything looks good, False otherwise.
    Logs actionable error messages so operators can fix the deployment.
    """
    global _cached_model
    _ensure_ml_libs()
    ok = True

    if not MODEL_PATH.is_file():
        logger.error(
            "[ML] CRITICAL: Trained model not found at %s. "
            "The file is required for recommendations to work. "
            "Ensure 'datasets/ml/travelmate_recommender_final.pkl' is present "
            "in your deployment (it should be tracked in Git via the .gitignore "
            "exception). If you cloned without LFS or with a shallow clone, "
            "re-clone fully or copy the .pkl file manually.",
            MODEL_PATH,
        )
        ok = False
    else:
        size_mb = MODEL_PATH.stat().st_size / (1024 * 1024)
        logger.info("[ML] Model artifact found: %s (%.1f MB)", MODEL_PATH.name, size_mb)

    if not FEATURES_PATH.is_file():
        logger.error(
            "[ML] CRITICAL: Destination features not found at %s. "
            "The file is required for building recommendation input features. "
            "Ensure 'datasets/ml/destination_features.csv' is tracked in Git "
            "and present in the deployment.",
            FEATURES_PATH,
        )
        ok = False
    else:
        logger.info("[ML] Feature dataset found: %s", FEATURES_PATH.name)

    if ok:
        # Quick integrity check: can we actually deserialize the model?
        try:
            if _cached_model is None:
                _cached_model = joblib.load(MODEL_PATH)
            model = _cached_model
            if not hasattr(model, "predict_proba"):
                logger.warning(
                    "[ML] Loaded model does not expose predict_proba(); "
                    "recommendations may fail at runtime."
                )
            else:
                logger.info("[ML] Model integrity check passed (predict_proba available).")
        except Exception as exc:
            logger.error(
                "[ML] Model file exists but failed to load: %s. "
                "The file may be corrupted. Re-obtain the artifact from "
                "the training pipeline or repository.",
                exc,
            )
            ok = False
            _cached_model = None

    return ok


# Run validation at import time so errors surface during startup.
# Skip during tests to avoid loading sklearn/scipy (adds ~13s).
import os as _os
if _os.getenv("TESTING", "").lower() in ("1", "true", "yes"):
    _artifacts_valid = False
else:
    _artifacts_valid = validate_ml_artifacts()

class MLEngine:
    def __init__(self):
        self.model = None
        self.destinations = None
        self._feature_names = None
        self._budget_values = None

        ml_path = str(ML_DIR)
        if ml_path not in sys.path:
            sys.path.insert(0, ml_path)

    @property
    def budget_values(self):
        if self._budget_values is None:
            from recommendation_features import BUDGET_VALUES
            self._budget_values = BUDGET_VALUES
        return self._budget_values

    @budget_values.setter
    def budget_values(self, value):
        self._budget_values = value

    def _load_artifacts(self):
        global _cached_model, _cached_destinations, _cached_feature_names
        _ensure_ml_libs()
        if self.model is not None and self.destinations is not None:
            return

        if not MODEL_PATH.is_file():
            raise FileNotFoundError(
                f"Model not found: {MODEL_PATH}. "
                "Ensure 'datasets/ml/travelmate_recommender_final.pkl' is "
                "present in the deployment. Check startup logs for details."
            )

        if not FEATURES_PATH.is_file():
            raise FileNotFoundError(
                f"Destination features not found: {FEATURES_PATH}. "
                "Ensure 'datasets/ml/destination_features.csv' is tracked "
                "in Git and present in the deployment."
            )

        if self.model is None:
            if _cached_model is not None:
                self.model = _cached_model
            else:
                self.model = joblib.load(MODEL_PATH)
                _cached_model = self.model

        if self.destinations is None:
            if _cached_destinations is not None:
                self.destinations = _cached_destinations
            else:
                destinations = pd.read_csv(
                    FEATURES_PATH,
                    dtype={"destination_id": str},
                )
                if destinations.empty:
                    raise ValueError("The destination feature dataset is empty.")
                _cached_destinations = destinations
                self.destinations = destinations

        if self._feature_names is None:
            if _cached_feature_names is not None:
                self._feature_names = _cached_feature_names
            else:
                feature_names = getattr(self.model, "feature_names_in_", None)

                if feature_names is None and hasattr(self.model, "named_steps"):
                    preprocessor = self.model.named_steps.get("preprocessing")
                    if preprocessor is not None:
                        feature_names = getattr(
                            preprocessor, "feature_names_in_", None
                        )

                if feature_names is None and hasattr(self.model, "named_steps"):
                    for step in self.model.named_steps.values():
                        feature_names = getattr(step, "feature_names_in_", None)
                        if feature_names is not None:
                            break

                self._feature_names = (
                    list(feature_names) if feature_names is not None else None
                )
                _cached_feature_names = self._feature_names

    @staticmethod
    def _derive_supported_categories(row) -> set:
        """Derive supported destination categories from primary category, description, and activity flags."""
        cats = set()
        primary = str(row.get("category") or "").strip().casefold()
        if primary:
            cats.add(primary)

        desc = str(row.get("description") or "").strip().casefold()
        has_adv = row.get("has_adventure_activities")
        try:
            if has_adv is not None and not pd.isna(has_adv) and float(has_adv) >= 1.0:
                cats.add("adventure")
        except (TypeError, ValueError):
            pass

        if "adventure" in desc or "trek" in desc or "rafting" in desc:
            cats.add("adventure")
        if "spiritual" in desc or "pilgrimage" in desc or "temple" in desc:
            cats.add("spiritual")
        if "cultural" in desc or "heritage" in desc or primary == "heritage":
            cats.add("cultural")
            cats.add("heritage")
        if "relax" in desc or primary == "beach":
            cats.add("relaxing")
        if "nature" in desc or primary in ("forest", "hill station"):
            cats.add("nature")

        return cats

    @staticmethod
    def _style_compatible_mask(df, travel_style: str):
        """Return a boolean mask of destinations compatible with the user's travel style."""
        style = str(travel_style or "").strip().casefold()
        if "supported_categories" not in df.columns:
            supported = df.apply(MLEngine._derive_supported_categories, axis=1)
        else:
            supported = df["supported_categories"]

        if style in ("adventure", "adventurous", "thrill"):
            return supported.apply(lambda cats: "adventure" in cats)
        if style in ("cultural", "culture", "heritage"):
            return supported.apply(lambda cats: "cultural" in cats or "heritage" in cats)
        if style in ("spiritual", "pilgrimage"):
            return supported.apply(lambda cats: "spiritual" in cats or "heritage" in cats)
        if style in ("relaxing", "relax", "leisure"):
            return supported.apply(
                lambda cats: "relaxing" in cats or "beach" in cats or "hill station" in cats or "nature" in cats
            )
        if style == "nature":
            return supported.apply(
                lambda cats: "nature" in cats or "forest" in cats or "hill station" in cats
            )
        return pd.Series(True, index=df.index)

    @staticmethod
    def _season_months(season):
        season = str(season or "").strip().casefold()
        mapping = {
            "summer": {3, 4, 5},
            "monsoon": {6, 7, 8, 9},
            "winter": {11, 12, 1, 2},
            "spring": {2, 3, 4},
            "autumn": {9, 10, 11},
        }
        return mapping.get(season, set())

    @staticmethod
    def _parse_season_range(value):
        _ensure_ml_libs()
        if pd.isna(value):
            return set()

        value = str(value).strip().casefold()
        if "all year" in value or value == "year":
            return set(range(1, 13))

        month_map = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4,
            "may": 5, "jun": 6, "jul": 7, "aug": 8,
            "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }

        parts = [
            part.strip()
            for part in value.replace("/", "-").split("-")
        ]
        if len(parts) != 2:
            return set()

        start = month_map.get(parts[0][:3])
        end = month_map.get(parts[1][:3])
        if start is None or end is None:
            return set()

        if start <= end:
            return set(range(start, end + 1))
        return set(range(start, 13)) | set(range(1, end + 1))

    def _season_match(self, preferred_season, destination_season):
        user_months = self._season_months(preferred_season)
        if not user_months:
            user_months = self._parse_season_range(preferred_season)

        destination_months = self._parse_season_range(destination_season)
        if not user_months or not destination_months:
            return 0.0

        return len(user_months & destination_months) / len(user_months)

    @staticmethod
    def _destination_budget_level(value):
        _ensure_ml_libs()
        if pd.isna(value):
            return np.nan
        if value <= 15000:
            return 1
        if value <= 40000:
            return 2
        return 3

    def _build_features(self, user_profile):
        _ensure_ml_libs()
        df = self.destinations.copy()

        required_destination_columns = {
            "destination_id", "destination_name", "category",
            "average_budget", "best_season",
        }
        missing = required_destination_columns - set(df.columns)
        if missing:
            raise ValueError(
                f"Destination dataset is missing columns: {sorted(missing)}"
            )

        for field in (
            "age", "travel_style", "budget",
            "preferred_category", "preferred_season",
        ):
            df[field] = user_profile[field]

        df["supported_categories"] = df.apply(self._derive_supported_categories, axis=1)
        pref_cat = str(user_profile["preferred_category"]).strip().casefold()
        df["category_match"] = df["supported_categories"].apply(
            lambda cats: 1 if pref_cat in cats else 0
        )

        budget_levels = {"Low": 1, "Medium": 2, "High": 3}
        user_level = budget_levels[user_profile["budget"]]
        df["budget_difference"] = (
            user_level
            - df["average_budget"].apply(self._destination_budget_level)
        ).abs()

        df["season_match"] = df["best_season"].apply(
            lambda season: self._season_match(
                user_profile["preferred_season"], season
            )
        )

        if "avg_hotel_price" not in df:
            df["avg_hotel_price"] = np.nan
        if "avg_hotel_rating" not in df:
            df["avg_hotel_rating"] = np.nan

        df["hotel_price_to_budget"] = (
            pd.to_numeric(df["avg_hotel_price"], errors="coerce")
            / pd.to_numeric(df["average_budget"], errors="coerce").replace(
                0, np.nan
            )
        )
        df["hotel_rating_available"] = (
            df["avg_hotel_rating"].notna().astype(int)
        )

        optional_numeric = [
            "ideal_duration", "num_hotels", "min_hotel_price",
            "max_hotel_price", "num_hotel_types", "num_attractions",
            "avg_attraction_rating", "num_attraction_categories",
            "num_activities", "avg_activity_price", "avg_activity_duration",
            "num_activity_categories", "has_adventure_activities",
            "num_restaurants", "num_cuisine_types",
            "avg_restaurant_rating", "avg_restaurant_price_level",
            "num_packages", "avg_package_price", "avg_package_days",
            "avg_package_nights", "num_package_partners",
            "has_hotel_data", "has_attraction_data", "has_activity_data",
            "has_restaurant_data", "has_package_data", "has_weather_data",
            "has_booking_data", "has_review_data", "total_bookings",
            "avg_booking_value", "confirmed_booking_rate", "total_reviews",
            "avg_review_rating", "pct_high_rating_reviews",
            "avg_annual_temperature", "temperature_volatility",
            "avg_annual_rainfall", "avg_humidity",
            "num_favorable_weather_months",
        ]
        for column in optional_numeric:
            if column not in df.columns:
                df[column] = np.nan

        if self._feature_names:
            absent = [c for c in self._feature_names if c not in df.columns]
            if absent:
                raise ValueError(
                    "The saved model expects feature columns that cannot "
                    f"be built from destination_features.csv: {absent}. "
                    "Check that the model and feature dataset are from "
                    "the same training run."
                )
            features = df[self._feature_names].copy()
        else:
            from recommendation_features import MODEL_FEATURES
            absent = [c for c in MODEL_FEATURES if c not in df.columns]
            if absent:
                raise ValueError(
                    f"Cannot build model features: {absent}"
                )
            features = df[MODEL_FEATURES].copy()

        return df, features

    def train(self, data=None):
        raise NotImplementedError(
            "Train the model offline; this engine only loads saved artifacts."
        )

    def recommend_profile(
        self,
        user_profile: Dict,
        top_k: int = 10,
        category_filter: Optional[str] = None,
    ) -> List[Dict]:
        required = [
            "age", "travel_style", "budget",
            "preferred_category", "preferred_season",
        ]
        missing = [
            field for field in required
            if field not in user_profile
            or user_profile[field] is None
            or str(user_profile[field]).strip() == ""
        ]
        if missing:
            raise ValueError(f"Missing required profile fields: {missing}")

        if not 1 <= top_k <= 20:
            raise ValueError("top_k must be between 1 and 20.")

        if user_profile["budget"] not in self.budget_values:
            raise ValueError("budget must be Low, Medium, or High.")
        _ensure_ml_libs()
        self._load_artifacts()
        if callable(getattr(self, "build_features", None)):
            enriched, features = self.build_features(
                user_profile,
                self.destinations.copy(),
            )
        else:
            enriched, features = self._build_features(user_profile)

        probabilities = self.model.predict_proba(features)
        classes = list(getattr(self.model, "classes_", []))

        positive_index = classes.index(1) if 1 in classes else len(classes) - 1
        enriched["ml_score"] = probabilities[:, positive_index]

        budget_limit = self.budget_values[user_profile["budget"]]
        destination_budget = pd.to_numeric(
            enriched["average_budget"], errors="coerce"
        )
        enriched["budget_compatibility"] = (
            1 - (
                (destination_budget - budget_limit).clip(lower=0)
                / budget_limit
            )
        ).clip(0, 1).fillna(0.5)

        enriched["recommendation_score"] = enriched["ml_score"]

        if "supported_categories" not in enriched.columns:
            enriched["supported_categories"] = enriched.apply(
                self._derive_supported_categories, axis=1
            )

        effective_category = category_filter or user_profile.get("preferred_category")
        if effective_category:
            eff_key = str(effective_category).strip().casefold()
            mask = enriched["supported_categories"].apply(lambda cats: eff_key in cats)
            filtered = enriched.loc[mask]
            if not filtered.empty:
                enriched = filtered

        style_mask = self._style_compatible_mask(enriched, user_profile.get("travel_style", ""))
        style_filtered = enriched.loc[style_mask]
        if not style_filtered.empty:
            enriched = style_filtered

        # Budget hard constraint: for Low budget, prefer destinations within budget limit
        if user_profile.get("budget") == "Low":
            dest_b = pd.to_numeric(enriched["average_budget"], errors="coerce")
            within_budget = enriched.loc[dest_b.isna() | (dest_b <= budget_limit)]
            if not within_budget.empty:
                enriched = within_budget

        ranked = enriched.sort_values(
            "ml_score", ascending=False, kind="mergesort"
        ).head(top_k)

        output_columns = [
            "destination_id", "destination_name", "state", "city",
            "category", "average_budget", "ideal_duration", "ml_score",
            "category_match", "season_match", "budget_compatibility",
            "recommendation_score",
        ]
        output_columns = [
            col for col in output_columns if col in ranked.columns
        ]

        results = []
        for rank_idx, record in enumerate(ranked[output_columns].to_dict(orient="records")):
            clean = {}
            for key, value in record.items():
                if pd.isna(value):
                    clean[key] = None
                elif hasattr(value, "item"):
                    clean[key] = value.item()
                else:
                    clean[key] = value
            # Qualitative match label without fabricating fake percentage numbers
            if rank_idx == 0:
                clean["match_label"] = "Top Match"
            elif rank_idx == 1:
                clean["match_label"] = "Great Match"
            else:
                clean["match_label"] = "Recommended Match"
            results.append(clean)

        return results

ml_engine = MLEngine()