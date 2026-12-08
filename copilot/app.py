"""Web interface for the Host Pricing Copilot (standard library only).

    export PARLEY_API_KEY=...
    python copilot/app.py              then open http://localhost:8020
    python copilot/app.py --offline    stub model, no key: shows the interface and the tools, not real language ability

The right-hand panel shows what happens behind the scenes: every tool call, its inputs and its outputs.
A key typed into the page stays in the browser tab and is sent with each request; it is never written to disk.
"""
import json
import os
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import Copilot, make_client, Refused  # noqa: E402
from tools import PricingTools  # noqa: E402

PORT = int(os.environ.get("PORT", 8020))
OFFLINE = "--offline" in sys.argv
TOOLS = PricingTools()
SESSIONS, CLIENTS = {}, {}

EXAMPLES = [
    "I have an entire flat in Camden that sleeps 4, with 2 bedrooms and 1 bathroom. What would a stay from 2026-10-02 to 2026-10-05 be priced at?",
    "Private room in a house in Hackney, sleeps 2, 1 bedroom, shared bathroom. Check in 2026-10-10, check out 2026-10-12.",
    "I have a flat in Islington. What should I charge?",
    "Entire flat in Westminster, sleeps 4, 2 bedrooms, 2026-12-24 to 2026-12-27. Is that overpriced at £400?",
]


def client_for(key):
    if OFFLINE:
        from tests.fake_llm import FakeClient
        return FakeClient()
    key = key or os.environ.get("PARLEY_API_KEY")
    if not key:
        raise ValueError("No API key: set PARLEY_API_KEY before starting, or paste a key into the page.")
    if key not in CLIENTS:
        CLIENTS[key] = make_client(key)
    return CLIENTS[key]


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Host Pricing Copilot</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;color:#1d1d1f;background:#f5f5f7;height:100vh;display:flex;flex-direction:column}
header{padding:12px 20px;background:#fff;border-bottom:1px solid #e3e3e8;display:flex;justify-content:space-between;align-items:center}
header b{font-size:17px}header small{color:#6e6e73}
main{flex:1;display:flex;min-height:0}
#chat{flex:1.3;display:flex;flex-direction:column;min-width:0}#log{flex:1;overflow:auto;padding:18px 22px}
.msg{max-width:88%;margin:0 0 12px;padding:10px 14px;border-radius:14px;white-space:pre-wrap}
.me{background:#0a5ad4;color:#fff;margin-left:auto;border-bottom-right-radius:4px}.bot{background:#fff;border:1px solid #e3e3e8;border-bottom-left-radius:4px}
.chips{padding:0 22px 6px;display:flex;gap:8px;flex-wrap:wrap}.chip{font-size:12.5px;background:#fff;border:1px solid #d2d2d7;border-radius:14px;padding:4px 10px;cursor:pointer;color:#0a5ad4}
form{display:flex;gap:8px;padding:12px 22px 16px}textarea{flex:1;resize:none;border:1px solid #d2d2d7;border-radius:10px;padding:10px;font:inherit;height:58px}
button.send{background:#0a5ad4;color:#fff;border:0;border-radius:10px;padding:0 20px;font:inherit;cursor:pointer}button:disabled{opacity:.5}
#side{flex:1;background:#fbfbfd;border-left:1px solid #e3e3e8;overflow:auto;padding:14px 18px}
#side h3{margin:2px 0 8px;font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:#6e6e73}
.tool{background:#fff;border:1px solid #e3e3e8;border-radius:10px;margin-bottom:10px}.tool summary{padding:8px 12px;cursor:pointer;font-weight:600}
.tool pre{margin:0;padding:8px 12px;border-top:1px solid #eee;font-size:12px;overflow:auto;max-height:260px}
.badge{display:inline-block;padding:1px 9px;border-radius:10px;font-size:12px;font-weight:600;margin-left:6px}.low{background:#ffe3e0;color:#a3170a}.medium{background:#fff1cc;color:#8a5a00}
.note{font-size:12.5px;color:#6e6e73;margin-top:12px}.key{margin-left:12px;font-size:12px}
@media(max-width:800px){main{flex-direction:column}#side{border-left:0;border-top:1px solid #e3e3e8;max-height:40vh}}
</style></head><body>
<header><div><b>Host Pricing Copilot</b> <small>London · a sense-check of the nightly price Airbnb quotes, not a price setter</small></div>
<div><input id="key" class="key" type="password" placeholder="Parley key (if not set in the environment)" size="30"></div></header>
<main><section id="chat"><div id="log"></div><div class="chips" id="chips"></div>
<form id="f"><textarea id="q" placeholder="Describe your listing and the stay: room type, guests, bedrooms, borough, dates..."></textarea><button class="send" id="go">Send</button></form></section>
<aside id="side"><h3>Behind the scenes</h3><div id="trace"><div class="note">Tool calls appear here: what the language model asked for, and what the code returned.</div></div>
<div class="note">Data: Inside Airbnb, London, 17 Sep 2026 (CC BY 4.0). Estimates are asking prices for one stay, not demand, bookings or revenue.</div></aside></main>
<script>
const EX=__EXAMPLES__;const log=document.getElementById('log'),q=document.getElementById('q'),go=document.getElementById('go'),sid=Math.random().toString(36).slice(2);
function add(t,c){const d=document.createElement('div');d.className='msg '+c;d.textContent=t;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
EX.forEach(e=>{const c=document.createElement('span');c.className='chip';c.textContent=e.slice(0,58)+'…';c.onclick=()=>{q.value=e;q.focus()};document.getElementById('chips').appendChild(c)});
add('Hi! Tell me about your London listing and the stay you want to price, and I will give you an estimate with a range, comparable listings and the warning signs.','bot');
function showTrace(tr,tokens){const el=document.getElementById('trace');el.innerHTML='';
 tr.forEach(t=>{const d=document.createElement('details');d.className='tool';d.open=true;let b='';if(t.output&&t.output.confidence)b='<span class="badge '+t.output.confidence+'">'+t.output.confidence+' confidence</span>';
  d.innerHTML='<summary>'+t.tool+b+'</summary><pre></pre>';d.querySelector('pre').textContent='INPUT\\n'+JSON.stringify(t.input,null,1)+'\\n\\nOUTPUT\\n'+JSON.stringify(t.output,null,1);el.appendChild(d)});
 if(!tr.length)el.innerHTML='<div class="note">No tool was called for this message.</div>';
 if(tokens){const n=document.createElement('div');n.className='note';n.textContent=tokens.calls+' model call(s), '+tokens.input+' tokens in / '+tokens.output+' out';el.appendChild(n)}}
document.getElementById('f').onsubmit=async ev=>{ev.preventDefault();const m=q.value.trim();if(!m)return;q.value='';add(m,'me');go.disabled=true;const w=add('Thinking…','bot');
 try{const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Api-Key':document.getElementById('key').value},body:JSON.stringify({session:sid,message:m})});
  const j=await r.json();if(j.error){w.textContent='Error: '+j.error}else{w.textContent=j.reply;showTrace(j.trace,j.tokens)}}catch(e){w.textContent='Error: '+e}go.disabled=false;log.scrollTop=log.scrollHeight};
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();document.getElementById('f').requestSubmit()}});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.replace("__EXAMPLES__", json.dumps(EXAMPLES)), "text/html")
        else:
            self._send(404, "{}")

    def do_POST(self):
        if self.path != "/api/chat":
            return self._send(404, "{}")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            sid = str(body.get("session") or uuid.uuid4())
            copilot = Copilot(tools=TOOLS, client=client_for(self.headers.get("X-Api-Key", "").strip()))
            out = copilot.chat(SESSIONS.get(sid, []), str(body.get("message", ""))[:4000])
            SESSIONS[sid] = out["history"][-40:]
            self._send(200, json.dumps({"reply": out["reply"], "trace": out["trace"], "tokens": out["tokens"]}, default=str))
        except Refused as exc:
            self._send(200, json.dumps({"error": str(exc)}))
        except Exception as exc:
            self._send(200, json.dumps({"error": f"{type(exc).__name__}: {exc}"}))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"Host Pricing Copilot on http://localhost:{PORT}  ({'offline stub' if OFFLINE else 'Parley'})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
