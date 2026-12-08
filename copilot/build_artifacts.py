"""Fit the pricing model once and save everything the copilot needs to copilot/artifacts/.

Run from the repository root, after notebooks 01 and 02 have produced data/:

    python copilot/build_artifacts.py

It repeats notebook 01's recipe (same split, same 99th-percentile cap, same gradient boosting on
listing + stay features) and notebook 03's recipe (80% ranges from half of the test hosts, honest
accuracy on the other half). It prints the test MAE so you can check it against the README (£79.2).
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import SEED, FEATS, NUM, gbm, nights_bucket  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = Path(__file__).resolve().parent / "artifacts"
OUT.mkdir(exist_ok=True)

for f in ["london_base.csv.gz", "london_listings_2026-09-17.csv.gz"]:
    if not (DATA / f).exists():
        sys.exit(f"missing data/{f}: run notebook 01 first (see README)")

base = pd.read_csv(DATA / "london_base.csv.gz")
dates = pd.read_csv(DATA / "london_listings_2026-09-17.csv.gz",
                    usecols=["id", "price_quote_checkin_date", "price_quote_checkout_date", "last_scraped"])
base = base.merge(dates, on="id", how="left", validate="one_to_one")
base["checkin"] = pd.to_datetime(base["price_quote_checkin_date"])
base["checkout"] = pd.to_datetime(base["price_quote_checkout_date"])

train = base[base["split"] == "train"].copy()
test = base[base["split"] == "test"].copy()
cap = train["price_gbp"].quantile(0.99)
train_fit = train[train["price_gbp"] <= cap]
print(f"train {len(train):,} | test {len(test):,} | cap £{cap:,.0f}")

# 1. the model (identical recipe to notebook 01)
model = gbm().fit(train_fit[FEATS], train_fit["price_gbp"])
test["pred"] = model.predict(test[FEATS])
mae = float(np.abs(test["pred"] - test["price_gbp"]).mean())
within20 = float((np.abs(test["pred"] - test["price_gbp"]) / test["price_gbp"] <= 0.20).mean())
print(f"test MAE £{mae:,.1f} (README: £79.2) | within ±20%: {within20:.0%} (README: 51%)")
if abs(mae - 79.2) > 2.0:
    print("WARNING: MAE differs from the README by more than £2; check library versions / data snapshot.")
joblib.dump(model, OUT / "model.joblib")

# 2. 80% ranges from half A of the test hosts; honest accuracy on half B (notebook 03)
rng = np.random.default_rng(SEED)
hosts = test["host_id"].unique()
half_a_hosts = set(rng.choice(hosts, size=len(hosts) // 2, replace=False))
A = test[test["host_id"].isin(half_a_hosts)]
B = test[~test["host_id"].isin(half_a_hosts)].copy()
ratio_a = A["price_gbp"] / A["pred"]
overall = ratio_a.quantile([0.10, 0.90]).values
ranges = {}
for room, g in A.assign(ratio=ratio_a).groupby("room_type"):
    lo, hi = (g["ratio"].quantile([0.10, 0.90]).values if len(g) >= 100 else overall)
    ranges[room] = {"low": float(lo), "high": float(hi), "n": int(len(g))}
default_range = {"low": float(overall[0]), "high": float(overall[1])}
B["range_low"] = B["pred"] * B["room_type"].map(lambda r: ranges.get(r, default_range)["low"])
B["range_high"] = B["pred"] * B["room_type"].map(lambda r: ranges.get(r, default_range)["high"])
coverage = float(B["price_gbp"].between(B["range_low"], B["range_high"]).mean())
med_abs_pct = float((np.abs(B["pred"] - B["price_gbp"]) / B["price_gbp"]).median())
print(f"half B: {len(B):,} listings | 80% range coverage {coverage:.0%} | median abs error {med_abs_pct:.0%}")

# 3. comparables pool = training listings only
pool = train[["id", "name", "room_type", "accommodates", "bedrooms", "stay_nights", "weekend_share",
              "latitude", "longitude", "checkin", "neighbourhood_cleansed", "price_gbp"]].copy()
pool = pool.dropna(subset=["accommodates", "bedrooms", "latitude", "longitude", "checkin"])
pool["nights_bucket"] = nights_bucket(pool["stay_nights"])
pool["has_weekend"] = pool["weekend_share"] > 0
pool.to_csv(OUT / "comps_pool.csv.gz", index=False)

# 4. metadata the tools need
boroughs = (train.groupby("neighbourhood_cleansed")[["latitude", "longitude"]].median()
            .round(5).to_dict("index"))
meta = {
    "snapshot_date": str(pd.to_datetime(base["last_scraped"]).mode().iloc[0].date()),
    "cap_gbp": float(cap),
    "test_mae_gbp": mae, "test_within_20pct": within20,
    "n_train": int(len(train)), "n_test": int(len(test)),
    "ranges": ranges, "default_range": default_range,
    "half_b": {"n": int(len(B)), "coverage_80": coverage, "median_abs_err_pct": med_abs_pct,
               "median_abs_err_pct_by_room": {r: float((np.abs(g["pred"] - g["price_gbp"]) / g["price_gbp"]).median())
                                              for r, g in B.groupby("room_type")}},
    "room_types": sorted(train["room_type"].dropna().unique().tolist()),
    "property_types": train["property_type"].value_counts().head(25).index.tolist(),
    "boroughs": boroughs,
    # central 90% of training check-in dates: a few listings quote stays months ahead (up to mid-2027), too
    # thinly to teach the model anything about those seasons, so a 1%-99% window would wave Christmas through
    "checkin_min": str(train["checkin"].quantile(0.05).date()),
    "checkin_max": str(train["checkin"].quantile(0.90).date()),
    "defaults": {c: float(train[c].median()) for c in
                 ["minimum_nights", "maximum_nights", "n_amenities"]},
}
(OUT / "meta.json").write_text(json.dumps(meta, indent=2))

# 5. evaluation set = half B (listing text + truth; the model never saw these hosts)
ev_cols = ["id", "host_id", "name", "description", "room_type", "property_type", "neighbourhood_cleansed",
           "accommodates", "bedrooms", "beds", "bathrooms_n", "bath_shared", "latitude", "longitude",
           "checkin", "checkout", "stay_nights", "lead_days", "price_gbp", "pred", "range_low", "range_high"]
B[ev_cols].to_csv(OUT / "eval_half_b.csv.gz", index=False)
print(f"saved artifacts to {OUT}")
