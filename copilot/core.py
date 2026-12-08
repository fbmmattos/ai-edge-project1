"""Shared definitions, copied from notebooks 01 and 03 so the copilot uses the exact same recipe."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

SEED = 42
LISTING_NUM = ["accommodates", "bedrooms", "beds", "bathrooms_n", "bath_shared",
               "minimum_nights", "maximum_nights", "latitude", "longitude", "n_amenities"]
STAY_NUM = ["stay_nights", "lead_days", "checkin_month", "checkin_dow", "weekend_share"]
CAT = ["room_type", "property_type", "neighbourhood_cleansed"]
NUM = LISTING_NUM + STAY_NUM
FEATS = NUM + CAT

# Comparable-listing rules (notebook 03): same type/size, nearby, similar dates, similar stay length.
MIN_COMPS = 5
TIERS = [(1, 1.0, 14), (2, 2.0, 14), (3, 2.0, 30)]   # (tier, radius km, check-in window days)
COMP_KEY = ["room_type", "accommodates", "bedrooms", "nights_bucket", "has_weekend"]


def gbm(num=NUM):
    """Gradient boosting on log price, listing + stay features (notebook 01)."""
    pre = ColumnTransformer([
        ("num", "passthrough", num),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1,
                               encoded_missing_value=-1, min_frequency=20), CAT),
    ], verbose_feature_names_out=False)
    reg = HistGradientBoostingRegressor(
        categorical_features=[f in CAT for f in num + CAT],
        max_iter=600, learning_rate=0.05, max_leaf_nodes=63, min_samples_leaf=30,
        l2_regularization=1.0, random_state=SEED)
    return TransformedTargetRegressor(Pipeline([("pre", pre), ("reg", reg)]), func=np.log, inverse_func=np.exp)


def nights_bucket(n):
    return pd.cut(n, [0, 1, 3, 6, 10_000], labels=["1", "2-3", "4-6", "7+"]).astype(str)


def km_from(lat, lon, lats, lons):
    la1, lo1, la2, lo2 = map(np.radians, (lat, lon, lats, lons))
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(h))


def weekend_share(checkin, checkout):
    """Share of nights that are Friday or Saturday (notebook 01)."""
    if checkout <= checkin:
        return np.nan
    return float(np.mean([d.dayofweek in (4, 5) for d in
                          pd.date_range(checkin, checkout - pd.Timedelta(days=1))]))
