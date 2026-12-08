"""A scripted stand-in for the Parley client, for testing the plumbing without an API key or network.

It does not understand language: it pulls a few facts out of the host's message with regexes, calls the
tools, and fills a fixed template. That is enough to test the tool loop, guardrails, UI and evaluation
code. It says nothing about how the real model behaves; only a live run does.
"""
import json
import re
import uuid
from types import SimpleNamespace as NS

BOROUGHS = ["Kensington and Chelsea", "Tower Hamlets", "Westminster", "Camden", "Hackney", "Islington",
            "Southwark", "Lambeth", "Croydon", "Barnet"]


def _facts(text):
    t = text.lower()
    f = {}
    for b in BOROUGHS:
        if b.lower() in t:
            f["borough"] = b
    for r in ["entire home/apt", "private room", "shared room", "hotel room"]:
        if r in t:
            f["room_type"] = r
    if "flat" in t or "apartment" in t or "entire" in t:
        f.setdefault("room_type", "Entire home/apt")
    if "private room" in t:
        f["room_type"] = "Private room"
    m = re.search(r"(?:sleeps|accommodates|for)\s+(\d+)", t)
    if m:
        f["accommodates"] = int(m.group(1))
    m = re.search(r"(\d+)\s*(?:bed(?:room)?s?|br)\b", t)
    if m:
        f["bedrooms"] = int(m.group(1))
    if "studio" in t:
        f["bedrooms"] = 0
    d = re.findall(r"(\d{4}-\d{2}-\d{2})", t)
    if len(d) >= 2:
        f["check_in"], f["check_out"] = d[0], d[1]
    return f


def _events(content, stop):
    yield NS(type="message_start", message=NS(usage=NS(input_tokens=100, output_tokens=0)))
    for i, b in enumerate(content):
        if b["type"] == "text":
            yield NS(type="content_block_start", index=i, content_block=NS(type="text", text=""))
            yield NS(type="content_block_delta", index=i, delta=NS(type="text_delta", text=b["text"]))
        else:
            yield NS(type="content_block_start", index=i, content_block=NS(type="tool_use", id=b["id"], name=b["name"]))
            js = json.dumps(b["input"])
            yield NS(type="content_block_delta", index=i, delta=NS(type="input_json_delta", partial_json=js[:10]))
            yield NS(type="content_block_delta", index=i, delta=NS(type="input_json_delta", partial_json=js[10:]))
        yield NS(type="content_block_stop", index=i)
    yield NS(type="message_delta", delta=NS(stop_reason=stop), usage=NS(output_tokens=50))


class _Messages:
    def create(self, stream=True, messages=None, **kw):
        # facts = everything the host has said in this conversation
        said = " ".join(m["content"] for m in messages if m["role"] == "user" and isinstance(m["content"], str))
        last = messages[-1]
        if last["role"] == "user" and isinstance(last["content"], list):          # tool results came back
            results = {}
            names = {}
            for m in messages:
                if m["role"] == "assistant":
                    for b in m["content"]:
                        if b["type"] == "tool_use":
                            names[b["id"]] = b["name"]
            for m in messages:
                if m["role"] == "user" and isinstance(m["content"], list):
                    for r in m["content"]:
                        results[names[r["tool_use_id"]]] = json.loads(r["content"])
            if "find_comparables" not in results and "estimate_price" in results and "error" not in results["estimate_price"]:
                args = _facts(said)
                return _events([{"type": "tool_use", "id": "t" + uuid.uuid4().hex[:6], "name": "find_comparables",
                                 "input": args}], "tool_use")
            e = results.get("estimate_price", {})
            if "error" in e:
                text = f"I could not estimate: {e.get('missing') or e.get('problems')}. Could you tell me more?"
            else:
                c = results.get("find_comparables", {})
                text = (f"Estimate: £{e['estimate_gbp']} per night (80% range £{e['range_low_gbp']} to £{e['range_high_gbp']}). "
                        f"Confidence: {e['confidence']}.\n{e['range_meaning']} {e['typical_error']} "
                        f"Comparables: {c.get('n', 0)}, median £{c.get('median_gbp', 'n/a')}.\n"
                        f"Watch-outs: {'; '.join(e['flags']) or 'none'}. Assumptions: {'; '.join(e['assumptions']) or 'none'}.\n"
                        f"Next step: check the comparables.")
            return _events([{"type": "text", "text": text}], "end_turn")
        f = _facts(said)
        if any(w in said.lower() for w in ("maximi", "overpriced", "underpriced", "optimal price")):
            if not all(k in f for k in ("room_type", "accommodates", "bedrooms", "borough")):
                return _events([{"type": "text", "text": "This data cannot tell you what maximises revenue. Tell me the room type, guests, bedrooms and borough and I can sense-check the quoted price."}], "end_turn")
        if all(k in f for k in ("room_type", "accommodates", "bedrooms", "borough")):
            return _events([{"type": "tool_use", "id": "t" + uuid.uuid4().hex[:6], "name": "estimate_price", "input": f}], "tool_use")
        need = [k for k in ("room_type", "accommodates", "bedrooms", "borough") if k not in f]
        return _events([{"type": "text", "text": f"Could you tell me the {', '.join(need)}?"}], "end_turn")


class FakeClient:
    def __init__(self):
        self.messages = _Messages()
