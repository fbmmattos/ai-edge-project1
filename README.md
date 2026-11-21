# London Airbnb nightly price: a pricing sense-check for hosts

15.071 The AI Edge (MIT Sloan, Fall 2026), Project 1. Team 43.

## Problem
Hosts usually price by browsing a few nearby listings, a noisy reference that many listings lack. We predict the nightly price Airbnb quotes for a stay from the listing's attributes, location, description and the stay's dates, with an uncertainty range: a **sense-check**, not a price setter.

## Data
[Inside Airbnb](https://insideairbnb.com/get-the-data/) London snapshot, 17 Sep 2026 (CC BY 4.0); notebook 01 downloads it into `data/` (git-ignored: no republication allowed). We model the 59,905 of 91,954 listings with a price. The target is Airbnb's **quote per night for one specific stay** (GBP): an asking price, not a booking or revenue.

## How to run
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                     # tested with Python 3.13
```
1. `01_london_price_baseline.ipynb`: data, features, host split, baseline and tabular models (~30 s).
2. `02_london_text_embeddings.ipynb`: adds text embeddings (`all-MiniLM-L6-v2`) (~3 min, Apple Silicon).
3. `03_host_use_cases.ipynb`: host-facing ranges, comparables, examples. No training (~5 s).

## Method
80/20 split by host; 5-fold host-grouped cross-validation inside training; test set used once; reviews, availability and revenue estimates excluded. Models: borough × room-type median baseline, ridge, and gradient boosting on log price with and without description text.

## Results on the full test set (11,279 listings)
| Model | MAE | Within ±20% |
|---|---|---|
| Baseline: borough × room-type median | £110.5 | 34% |
| Ridge, listing + stay | £89.1 | 44% |
| Gradient boosting, listing + stay | £79.2 | 51% |
| **Gradient boosting + description text** | **£78.7** | **51%** |

Structured features do most of the work (−28% vs baseline); text gain **small and suggestive** (−0.7%).

## Host use cases (notebook 03: a subset, not the headline result)
From half of the test hosts (5,461 listings) and six sampled examples:

- **Typical error and range:** median absolute error 20% (32% miss >30%); the 80% range contains 79% of quotes.
- **Comparables:** 58% have ≥5 strict comparables (same type/size, nearby, similar dates); MAE £57 vs their £71.

## Limits
**Asking prices only.** No bookings, occupancy or revenue: a gap from the prediction is not overpricing, an optimal price or lost revenue. **Missing information, one snapshot.** No photos, reviews or finish; September 2026 data, mostly Sep–Oct stays; errors are largest at price extremes and last-minute stays.
