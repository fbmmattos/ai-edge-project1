"""The two tools the copilot's language model can call.

Everything numeric lives here, in plain code, not in the language model:

* estimate_price: the notebook-01 gradient-boosting model, an 80% range measured on held-out hosts,
  and deterministic guardrail flags (last-minute stay, out-of-season dates, very high prices, thin
  comparables, assumed inputs). The confidence label is computed here, never written by the LLM.
* find_comparables: the notebook-03 strict comparables (same type/size/stay, nearby, similar dates).

The copilot's "today" is the snapshot date of the training data (as_of), because the model has only
seen stays quoted from that date. A live deployment would refresh the data and retrain.
"""
import json
from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from core import (FEATS, MIN_COMPS, TIERS, COMP_KEY, km_from, nights_bucket, weekend_share)

ART = Path(__file__).resolve().parent / "artifacts"
ESSENTIAL = ["room_type", "accommodates", "bedrooms", "borough"]

_PROPS = {
    "room_type": {"type": "string", "description": "Airbnb room type: 'Entire home/apt', 'Private room', 'Shared room' or 'Hotel room'."},
    "accommodates": {"type": "integer", "description": "Maximum number of guests."},
    "bedrooms": {"type": "integer", "description": "Number of bedrooms (0 for a studio)."},
    "beds": {"type": "integer", "description": "Number of beds."},
    "bathrooms": {"type": "number", "description": "Number of bathrooms (0.5 for a half bath)."},
    "bathroom_shared": {"type": "boolean", "description": "True if the bathroom is shared with other guests or the host."},
    "property_type": {"type": "string", "description": "Airbnb property type, e.g. 'Entire rental unit', 'Private room in home'."},
    "borough": {"type": "string", "description": "London borough or neighbourhood name, e.g. 'Camden', 'Hackney', 'Westminster'."},
    "latitude": {"type": "number", "description": "Latitude, only if the host gave coordinates."},
    "longitude": {"type": "number", "description": "Longitude, only if the host gave coordinates."},
    "n_amenities": {"type": "integer", "description": "Number of amenities listed, only if the host said."},
    "minimum_nights": {"type": "integer", "description": "The listing's minimum-night rule, only if the host said."},
    "check_in": {"type": "string", "description": "Check-in date of the stay to price, YYYY-MM-DD."},
    "check_out": {"type": "string", "description": "Check-out date of the stay to price, YYYY-MM-DD."},
}


def _spec(name, description):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": _PROPS, "required": []}}


TOOL_SPECS = [
    _spec("estimate_price",
          "Estimate the nightly price Airbnb would quote for this listing and stay, with an 80% range, a "
          "confidence label and warning flags. Pass only facts the host actually gave; leave unknown fields "
          "out. If an essential field (room_type, accommodates, bedrooms, borough) is missing it returns "
          "an error naming what is missing instead of an estimate."),
    _spec("find_comparables",
          "List up to five comparable London listings (same room type, guests and bedrooms, nearby, similar "
          "dates and stay length) with their quoted nightly prices, plus the median and quartiles. Same "
          "inputs as estimate_price."),
]


class PricingTools:
    def __init__(self, art_dir=ART, as_of=None):
        art_dir = Path(art_dir)
        if not (art_dir / "model.joblib").exists():
            raise FileNotFoundError(f"{art_dir}/model.joblib not found: run python copilot/build_artifacts.py first")
        self.model = joblib.load(art_dir / "model.joblib")
        self.meta = json.loads((art_dir / "meta.json").read_text())
        pool = pd.read_csv(art_dir / "comps_pool.csv.gz", parse_dates=["checkin"])
        self.pool = {k: g for k, g in pool.groupby(COMP_KEY)}
        self.as_of = date.fromisoformat(as_of or self.meta["snapshot_date"])
        self._boroughs = {b.lower(): b for b in self.meta["boroughs"]}
        self._rooms = {r.lower(): r for r in self.meta["room_types"]}

    # ---------------------------------------------------------------- input handling
    def _normalise(self, a):
        """Turn the model's arguments into a clean case. Returns (case, missing, assumptions, problems)."""
        assumptions, problems = [], []
        room = self._rooms.get(str(a["room_type"]).lower()) if a.get("room_type") else None
        if a.get("room_type") and room is None:
            problems.append(f"unknown room_type '{a['room_type']}'; use one of {self.meta['room_types']}")
        borough = None
        if a.get("borough"):
            borough = self._boroughs.get(str(a["borough"]).strip().lower())
            if borough is None:
                problems.append(f"unknown borough '{a['borough']}'; use one of {sorted(self.meta['boroughs'])}")
        missing = [k for k in ("room_type", "accommodates", "bedrooms", "borough") if a.get(k) is None or a.get(k) == ""]

        # stay
        try:
            if a.get("check_in") and a.get("check_out"):
                cin, cout = pd.Timestamp(a["check_in"]), pd.Timestamp(a["check_out"])
            else:
                cin = pd.Timestamp(self.as_of + timedelta(days=21))
                cout = cin + pd.Timedelta(days=2)
                assumptions.append(f"no stay dates given: assumed a 2-night stay from {cin.date()}")
        except Exception:
            problems.append("check_in / check_out must be dates in YYYY-MM-DD format")
            cin = cout = None
        if cin is not None and cout <= cin:
            problems.append("check_out must be after check_in")

        case = dict(room_type=room, borough=borough, accommodates=a.get("accommodates"),
                    bedrooms=a.get("bedrooms"), beds=a.get("beds"), bathrooms_n=a.get("bathrooms"),
                    bath_shared=None if a.get("bathroom_shared") is None else float(bool(a["bathroom_shared"])),
                    property_type=a.get("property_type"), cin=cin, cout=cout)
        d = self.meta["defaults"]
        for key, field in (("minimum_nights", "minimum_nights"), ("n_amenities", "n_amenities")):
            if a.get(key) is None:
                assumptions.append(f"{key} not given: used the typical London value ({d[field]:.0f})")
            case[key] = a.get(key) if a.get(key) is not None else d[field]
        case["maximum_nights"] = d["maximum_nights"]
        lat, lon = a.get("latitude"), a.get("longitude")
        if lat is not None and lon is not None:
            case["latitude"], case["longitude"], case["location_basis"] = lat, lon, "coordinates"
        elif borough:
            c = self.meta["boroughs"][borough]
            case["latitude"], case["longitude"], case["location_basis"] = c["latitude"], c["longitude"], "borough centre"
        else:
            case["latitude"] = case["longitude"] = None
            case["location_basis"] = "unknown"
        return case, missing, assumptions, problems

    def _features(self, c):
        lead = max((c["cin"].date() - self.as_of).days, 0)
        nights = (c["cout"] - c["cin"]).days
        row = {"accommodates": c["accommodates"], "bedrooms": c["bedrooms"], "beds": c["beds"],
               "bathrooms_n": c["bathrooms_n"], "bath_shared": c["bath_shared"],
               "minimum_nights": c["minimum_nights"], "maximum_nights": c["maximum_nights"],
               "latitude": c["latitude"], "longitude": c["longitude"], "n_amenities": c["n_amenities"],
               "stay_nights": nights, "lead_days": lead, "checkin_month": c["cin"].month,
               "checkin_dow": c["cin"].dayofweek, "weekend_share": weekend_share(c["cin"], c["cout"]),
               "room_type": c["room_type"], "property_type": c["property_type"] or "unknown",
               "neighbourhood_cleansed": c["borough"]}
        X = pd.DataFrame([row])[FEATS]
        for col in X.columns:
            if col not in ("room_type", "property_type", "neighbourhood_cleansed"):
                X[col] = pd.to_numeric(X[col], errors="coerce")
        return X, lead, nights

    # ---------------------------------------------------------------- comparables
    def _comps(self, c, nights, wk):
        """Notebook-03 comparables. With exact coordinates: within 1-2 km. With only a borough: the same
        borough (the borough centre says nothing about distance). Returns (tier, DataFrame) or (None, None)."""
        cand = self.pool.get((c["room_type"], float(c["accommodates"]), float(c["bedrooms"]),
                              str(nights_bucket(pd.Series([nights])).iloc[0]), bool(wk > 0)))
        if cand is None:
            return None, None
        gap = (cand["checkin"] - c["cin"]).abs().dt.days.values
        if c["location_basis"] == "coordinates":
            dist = km_from(c["latitude"], c["longitude"], cand.latitude.values, cand.longitude.values)
        else:
            dist = np.where(cand["neighbourhood_cleansed"].values == c["borough"], 0.0, np.inf)
        for tier, km, days in TIERS:
            m = (dist <= km) & (gap <= days)
            if m.sum() >= MIN_COMPS:
                return tier, cand[m].assign(km=dist[m], gap=gap[m])
        return None, None

    # ---------------------------------------------------------------- tools
    def estimate_price(self, **a):
        c, missing, assumptions, problems = self._normalise(a)
        if problems:
            return {"error": "invalid_input", "problems": problems}
        if missing:
            return {"error": "missing_essential_inputs", "missing": missing,
                    "message": "Ask the host for these before estimating; do not guess them."}
        X, lead, nights = self._features(c)
        est = float(self.model.predict(X)[0])
        rng = self.meta["ranges"].get(c["room_type"], self.meta["default_range"])
        low, high = est * rng["low"], est * rng["high"]
        hb = self.meta["half_b"]
        wk = X["weekend_share"].iloc[0]
        tier, comps = self._comps(c, nights, 0 if np.isnan(wk) else wk)

        flags = []
        if lead <= 7:
            flags.append("last_minute_stay: estimates are least accurate for stays within a week of booking")
        if not (self.meta["checkin_min"] <= str(c["cin"].date()) <= self.meta["checkin_max"]):
            flags.append(f"outside_training_dates: 90% of the stays the model learned from start between "
                         f"{self.meta['checkin_min']} and {self.meta['checkin_max']}; seasonal effects are unknown")
        if est > self.meta["cap_gbp"]:
            flags.append(f"very_high_price: above £{self.meta['cap_gbp']:,.0f}, where the model was not trained and errors are largest")
        if comps is None:
            flags.append("thin_comparables: fewer than 5 closely matching listings, so there is no market check")
        if c["location_basis"] == "borough centre":
            flags.append("coarse_location: used the borough's centre, not the exact address; within-borough price differences are missed")
        reasons = [f.split(":")[0] for f in flags if not f.startswith("coarse_location")]
        if len(assumptions) >= 3:
            reasons.append("many_assumed_inputs")
        confidence = "low" if reasons else "medium"

        out = {
            "estimate_gbp": round(est), "range_low_gbp": round(low), "range_high_gbp": round(high),
            "range_meaning": f"In held-out testing, about {hb['coverage_80']:.0%} of Airbnb's quoted prices for "
                             f"listings like this fell inside this range (target 80%).",
            "typical_error": f"The median miss for {c['room_type']} listings was about "
                             f"{hb['median_abs_err_pct_by_room'].get(c['room_type'], hb['median_abs_err_pct']):.0%} of the quote.",
            "confidence": confidence, "confidence_reasons": reasons or ["no warning flags (never 'high': asking prices only)"],
            "flags": flags, "assumptions": assumptions,
            "stay_used": {"check_in": str(c["cin"].date()), "check_out": str(c["cout"].date()), "nights": nights,
                          "days_ahead_of_snapshot": lead},
            "location_basis": c["location_basis"],
            "what_this_is": "Predicted asking price Airbnb quotes for this stay. Not demand, bookings, revenue or an optimal price.",
        }
        if comps is not None:
            out["comparables"] = {"tier": tier, "n": int(len(comps)),
                                  "median_gbp": round(float(comps["price_gbp"].median())),
                                  "p25_gbp": round(float(comps["price_gbp"].quantile(0.25))),
                                  "p75_gbp": round(float(comps["price_gbp"].quantile(0.75)))}
        return out

    def find_comparables(self, **a):
        c, missing, _, problems = self._normalise(a)
        if problems:
            return {"error": "invalid_input", "problems": problems}
        if missing:
            return {"error": "missing_essential_inputs", "missing": missing}
        _, _, nights = self._features(c)
        wk = weekend_share(c["cin"], c["cout"])
        tier, comps = self._comps(c, nights, 0 if np.isnan(wk) else wk)
        if comps is None:
            return {"n": 0, "message": "Fewer than 5 closely matching listings nearby for these dates; no reliable market check."}
        where = {1: "within 1 km", 2: "within 2 km", 3: "within 2 km"}[tier] if a.get("latitude") is not None \
            and a.get("longitude") is not None else "in the same borough"
        window = {1: 14, 2: 14, 3: 30}[tier]
        radius = f"{where}, check-in within {window} days"
        ex = comps.sort_values(["km", "gap"]).head(5)
        return {"n": int(len(comps)), "criteria": f"same room type, guests, bedrooms and stay length; {radius}",
                "median_gbp": round(float(comps["price_gbp"].median())),
                "p25_gbp": round(float(comps["price_gbp"].quantile(0.25))),
                "p75_gbp": round(float(comps["price_gbp"].quantile(0.75))),
                "closest": [{"name": str(r["name"])[:70], "price_gbp": round(float(r["price_gbp"])),
                             "km": None if not np.isfinite(r["km"]) or r["km"] == 0 and where == "in the same borough" else round(float(r["km"]), 2), "check_in": str(r["checkin"].date())}
                            for _, r in ex.iterrows()]}

    def run(self, name, args):
        try:
            fn = {"estimate_price": self.estimate_price, "find_comparables": self.find_comparables}[name]
            return fn(**args)
        except Exception as exc:   # tool errors go back to the model, they never crash the loop
            return {"error": "tool_failed", "detail": f"{type(exc).__name__}: {exc}"}
