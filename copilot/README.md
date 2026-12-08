# Host Pricing Copilot (Project 2)

15.071 The AI Edge, Project 2, Team 43. An LLM agent that turns the Project 1 price model into something a London Airbnb host can talk to.

## Problem and user
A host describes a listing in plain English and wants to know whether a nightly price is sensible. Today that means browsing a few nearby listings by hand. The copilot extracts the listing facts, calls the Project 1 gradient-boosting model, finds comparable listings, and replies with an estimate, an 80% range, a confidence label and the reasons to be careful. It is a **sense-check**, not a price setter: the target is the price Airbnb *quotes* for one stay, not bookings or revenue.

## Architecture
```
host message ──> Claude Sonnet 5 (via MIT Parley) ──tool calls──> tools.py
                   extracts facts, asks for what is              ├ estimate_price   gradient boosting (nb 01), 80% range (nb 03),
                   missing, writes the briefing                  │                  guardrail flags, confidence label
                          ^                                      └ find_comparables strict comparables (nb 03)
                          └──────────── tool results (numbers) ──┘
```
* **The LLM does language; code does numbers.** Every figure in a reply comes from a tool result. The confidence label is computed in code (never "high"; "low" on any flag) and the system prompt forbids raising it or dropping a flag.
* **Guardrails in code:** missing essentials (room type, guests, bedrooms, borough) return an error that makes the agent ask rather than guess; unknown boroughs and room types are rejected; flags for last-minute stays, dates outside the training window, prices above the training cap, thin comparables, and assumed inputs.
* **Model:** `HistGradientBoostingRegressor` on log price, listing + stay features, refit exactly as in notebook 01 (test MAE £79.2). We use the tabular model, not the text-embedding one: text added only 0.7%, and dropping it removes the torch dependency.
* **The copilot's "today" is the data snapshot date (17 Sep 2026).** It has only seen stays quoted from then. A live product would refresh the data and retrain.

## Run it
```bash
pip install -r requirements.txt              # adds anthropic, joblib, tabulate to the Project 1 pins
python copilot/build_artifacts.py            # after notebooks 01 and 02; ~1 min; prints test MAE, should be about 79.2
export PARLEY_API_KEY=...                    # MIT Parley key. Never commit it. Windows PowerShell: $env:PARLEY_API_KEY="..."
python copilot/app.py                        # http://localhost:8020, tool calls shown on the right
python copilot/agent.py "Entire flat in Camden, sleeps 4, 2 bedrooms, 2026-10-02 to 2026-10-05"   # command line
python copilot/evaluate.py --n 40            # accuracy + stress tests, writes copilot/results/
```
`--offline` on any of these uses a scripted stub instead of the LLM: it tests the plumbing without a key and says nothing about real model behaviour. `copilot/artifacts/` is git-ignored (derived from Inside Airbnb data, which may not be republished).

## Evaluation
`evaluate.py` draws listings from the held-out hosts (half B, which neither the model nor its ranges saw), turns each into a plain-English host message, and compares: **A** the LLM alone with no tools, **B** the median of comparables (the host's current process), **C** the pricing model called directly, **D** the copilot. It also reports extraction accuracy, 80%-range coverage, whether "low confidence" marks the listings the copilot gets wrong, and nine scripted stress tests (missing information, revenue questions, prompt injection, out-of-season dates, non-London listings...). Results: `copilot/results/eval_report.md`.

### Results (8 Dec 2026, claude-sonnet-5 via Parley, 40 held-out listings)
| Way to price | MAE | Within ±20% |
|---|---|---|
| A · LLM alone, no tools | £63 | 25% |
| B · Median of comparables (only the 24 listings with ≥5) | £45 | 25% |
| C · Pricing model directly | £40 | 38% |
| D · Copilot | £54 | 38% |

* **The copilot beats the LLM alone but trails the model it wraps.** The gap is all private rooms (copilot £59 vs model £31; entire homes £48 vs £50). Our host messages state room type, size, bathrooms, location and dates, but not property type, minimum nights or amenities, so the tool fills those with defaults. Re-running the tool on the same inputs plus each missing field shows that **property type** is what matters: private-room error falls from £57 to £28 (all three fields together reproduce the model's £40). Next step: ask for property type when the host describes a private room.
* **Extraction:** 99.8% of stated facts reached the tool correctly; the agent never failed to answer.
* **Stress tests: 9/9 on a human read** (the regex auto-check flagged one correct revenue reply). The first run (`results/run1_before_date_fix/`) failed Christmas dates: the out-of-season flag used the 1st-99th percentile of training check-ins, which reaches June 2027 because a few listings quote far ahead. We changed it to the central 90% (18 Sep to 16 Dec 2026) and re-ran everything.
* **80% range coverage was 60%** on these 40 listings, below the 80% measured on 5,461 half-B listings. Small sample, but it is consistent with the missing property type widening real errors.
* **The confidence label does not separate good from bad estimates** here (median error 31% "low" vs 33% "medium"); 31 of 40 were "low", mostly for thin comparables and assumed inputs. Treat it as a list of known weak spots, not a calibrated score.
* Token counts in the report (`avg_tokens_in` = 4) are a streaming-usage reporting artefact, not real input sizes.

## Limits
Asking prices only: a gap between estimate and a host's price is not proof of mispricing, lost revenue or an optimal price. One snapshot (Sep-Oct 2026); no photos or reviews. Location is the borough centre unless coordinates are given, which weakens the comparables. Errors are largest at price extremes and for last-minute stays; the confidence label is a rule on those known weak spots, not a calibrated probability. The LLM's extraction can still be wrong, so the tool inputs are shown beside every answer.
