"""The model behind the agent. chat() takes our own plain message list and hides which provider answers.

A message is one of:
  {"role": "system" | "user", "text"}
  {"role": "assistant", "text", "calls": [...], "raw": what chat() returned}
  {"role": "tool", "id", "name", "text"}          (one per call, in the order of the calls)
A tool is {"name", "about", "params": {name: what it is}, "optional": [names]}; every value is a string.

Every request goes through the Sprites gateway, so there is no key here. Config:
  "brain"        use this provider only ("gemini", "mistral", ...). Without it: gemini, then the first other one connected.
  "brain_model"  the model: a name for the chosen provider, or {"gemini": "...", "mistral": "..."}.
  "brain_daily"  model requests a day, at most (default 200; tries that failed count too).
"""
import datetime as dt
import json
import re
import time
import uuid

from . import config, gateway, ledger, tools

GEMINI_MODEL = "gemini-3.8-flash"  # stable, takes tools, and on Google's free tier (Gemini API docs, Dec 2026)
GEMINI_BACKUP = "gemini-3.5-flash-lite"  # takes the last try when the default is busy; a model the owner chose is never swapped
# provider: (path after the host, default model, extra fields this provider needs)
OPENAI_LIKE = {
    "mistral": ("/v1/chat/completions", "mistral-large-latest", {}),
    "cerebras": ("/v1/chat/completions", "gpt-oss-120b", {}),
    "together_ai": ("/v1/chat/completions", "zai-org/GLM-5.3-Flash", {}),
    # OpenAI takes tools on chat completions only with reasoning off
    "openai": ("/v1/chat/completions", "gpt-6-luna", {"reasoning_effort": "none"}),
    "fireworks": ("/inference/v1/chat/completions", "accounts/fireworks/models/kimi-k2-instruct-0905", {}),
    "deepinfra": ("/v1/openai/chat/completions", "moonshotai/Kimi-K3", {}),
}
PROVIDERS = ["gemini"] + list(OPENAI_LIKE)
PER_RUN = 12
MAX_TOKENS = 8192
WAITS = (1, 3)  # seconds before the 2nd and 3rd try
RETRY = {429, 500, 502, 503, 504}
SKIP_SIGNATURE = "skip_thought_signature_validator"  # Google's documented value for a call Gemini did not make itself
LOCK = ledger.Lock("brain.lock")
_sleep = time.sleep


class BrainError(Exception):
    """The model could not answer. The message is written for the owner."""


class NoBrain(BrainError):
    """No model is connected."""

    def __init__(self, provider="gemini"):
        self.link = gateway.setup_url(provider)
        super().__init__(f"No AI model is connected, so the agent can't think yet. Connect {provider} here: {self.link} "
                         "(everything else keeps working).")


class Cap(BrainError):
    """A hard limit on model calls was reached."""


class Budget:
    """At most PER_RUN requests for one run, tries that failed included."""

    def __init__(self, left=PER_RUN):
        self.left = left

    def spend(self):
        if self.left <= 0:
            raise Cap(f"I stopped after {PER_RUN} model calls, the limit for one task.")
        limit = config.load().get("brain_daily")
        limit = 200 if limit is None else int(limit)
        today = dt.date.today().isoformat()
        with LOCK:
            try:
                with open(ledger.path("brain.json")) as f:
                    d = json.load(f)
            except FileNotFoundError:
                d = {}
            except ValueError:  # not knowing the count must not mean "no limit"
                raise BrainError("brain.json, which counts the model calls, is damaged. Delete it to start again.")
            n = d.get("calls", 0) if d.get("day") == today else 0
            if n >= limit:
                raise Cap(f"The agent has used its {limit} model calls for today. "
                          'It starts again tomorrow, or raise "brain_daily" in config.json.')
            ledger.write_private(ledger.path("brain.json"), json.dumps({"day": today, "calls": n + 1}))
        self.left -= 1


def choose():
    """The provider that will answer, or NoBrain."""
    forced = config.load().get("brain")
    if forced:
        if forced not in PROVIDERS:
            raise BrainError(f'"brain" in config.json must be one of: {", ".join(PROVIDERS)}')
        if not tools.connected(forced):
            raise NoBrain(forced)
        return forced
    for p in PROVIDERS:
        if tools.connected(p):
            return p
    raise NoBrain()


def model_for(provider):
    want = config.load().get("brain_model")
    if isinstance(want, dict):
        want = want.get(provider)
    model = str(want or (GEMINI_MODEL if provider == "gemini" else OPENAI_LIKE[provider][1]))
    if provider == "gemini" and not re.match(r"^[\w.-]+$", model):  # it goes into the URL
        raise BrainError(f'"brain_model" is not a Gemini model name: {model[:60]!r}')
    return model


def chat(messages, tools, budget=None):
    """One turn. Returns {"text", "calls": [{"name", "args", "id"}], "raw"}; put raw back on the assistant message."""
    provider = choose()
    budget = budget or Budget()
    if provider == "gemini":
        model = model_for(provider)
        path, body = _gemini_request(messages, tools, model)
        backup = path.replace(model, GEMINI_BACKUP) if model == GEMINI_MODEL else None
        out = _gemini_reply(_post(provider, path, body, budget, backup))
    else:
        path, body = _openai_request(provider, messages, tools, model_for(provider))
        out = _openai_reply(provider, _post(provider, path, body, budget))
    if not out["text"] and not out["calls"]:
        raise BrainError(f"{provider} sent an empty reply. Try again.")
    return out


def _post(provider, path, body, budget, backup=None):
    why = ""
    for i in range(len(WAITS) + 1):
        budget.spend()
        try:
            return gateway.request(provider, "POST", backup if backup and i == len(WAITS) else path, body)
        except gateway.HTTPError as e:
            if e.code not in RETRY:
                raise BrainError(f"{provider} refused the request: {str(e)[:300]}")
            why = "is over its rate limit (the free quota may be used up)" if e.code == 429 else f"is having trouble ({e.code})"
        except (OSError, ValueError) as e:
            why = f"could not be reached ({type(e).__name__})"
        if i < len(WAITS):
            _sleep(WAITS[i])
    raise BrainError(f"{provider} {why}. Try again in a few minutes.")


def _schema(t):
    return {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in t["params"].items()},
            "required": [k for k in t["params"] if k not in (t.get("optional") or ())]}


# ---------- Gemini ----------

def _gemini_request(messages, tools, model):
    system = "\n\n".join(m["text"] for m in messages if m["role"] == "system")
    contents, answering = [], False
    for m in messages:
        if m["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": m["text"]}]})
        elif m["role"] == "assistant":
            contents.append(_gemini_turn(m))
        elif m["role"] == "tool":
            part = {"functionResponse": {"name": m["name"], "response": {"result": m["text"]}}}
            if not m["id"].startswith("pk-"):  # an id we made up is unknown to Gemini
                part["functionResponse"]["id"] = m["id"]
            if answering:  # answers to calls made together go back together
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
        answering = m["role"] == "tool"
    body = {"contents": contents, "generationConfig": {"maxOutputTokens": MAX_TOKENS}}
    if model.startswith("gemini-3"):
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if tools:
        decl = []
        for t in tools:
            d = {"name": t["name"], "description": t["about"]}
            if t["params"]:  # an object schema with no properties is not valid there
                d["parameters"] = _schema(t)
            decl.append(d)
        body["tools"] = [{"functionDeclarations": decl}]
        body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
    return f"/v1beta/models/{model}:generateContent", body


def _gemini_turn(m):
    raw = m.get("raw") or {}
    if raw.get("provider") == "gemini":
        return raw["content"]  # exactly as it came: Gemini checks the thought signatures inside
    parts = [{"text": m["text"]}] if m.get("text") else []
    for i, c in enumerate(m.get("calls") or []):
        part = {"functionCall": {"name": c["name"], "args": c["args"]}}
        if not c["id"].startswith("pk-"):
            part["functionCall"]["id"] = c["id"]
        if i == 0:
            part["thoughtSignature"] = SKIP_SIGNATURE
        parts.append(part)
    return {"role": "model", "parts": parts or [{"text": "(no reply)"}]}


def _gemini_reply(r):
    r = r if isinstance(r, dict) else {}
    cand = (r.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text") or "" for p in parts if not p.get("thought")).strip()
    calls = []
    for p in parts:
        fc = p.get("functionCall")
        if fc:
            calls.append({"name": str(fc.get("name") or ""), "args": fc.get("args") or {},
                          "id": str(fc.get("id") or "pk-" + uuid.uuid4().hex[:8])})
    if not text and not calls:
        why = (r.get("promptFeedback") or {}).get("blockReason") or cand.get("finishReason")
        if why and why != "STOP":
            raise BrainError(f"gemini gave no answer ({why}). Try saying it another way.")
    return {"text": text, "calls": calls, "raw": {"provider": "gemini", "content": {"role": "model", "parts": parts}}}


# ---------- everyone who speaks OpenAI's chat completions ----------

def _openai_request(provider, messages, tools, model):
    path, _, extra = OPENAI_LIKE[provider]
    out = []
    for m in messages:
        if m["role"] in ("system", "user"):
            out.append({"role": m["role"], "content": m["text"]})
        elif m["role"] == "assistant":
            d = {"role": "assistant", "content": m.get("text") or ""}
            if m.get("calls"):
                d["tool_calls"] = [{"id": c["id"], "type": "function",
                                    "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                                   for c in m["calls"]]
            out.append(d)
        else:
            out.append({"role": "tool", "tool_call_id": m["id"], "content": m["text"]})
    body = dict({"model": model, "messages": out}, **extra)
    body["max_completion_tokens" if provider == "openai" else "max_tokens"] = MAX_TOKENS
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["about"],
                                                           "parameters": _schema(t)}} for t in tools]
        body["tool_choice"] = "auto"
    return path, body


def _openai_reply(provider, r):
    msg = ((r if isinstance(r, dict) else {}).get("choices") or [{}])[0].get("message") or {}
    text = msg.get("content") or ""
    if isinstance(text, list):  # Mistral can answer in chunks
        text = "".join(c.get("text") or "" for c in text if isinstance(c, dict) and c.get("type") == "text")
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function") or {}
        args = fn.get("arguments")
        if not isinstance(args, dict):
            try:
                args = json.loads(args or "{}")
            except ValueError:
                args = None
        if not isinstance(args, dict):
            args = {"unreadable": "1"}  # Tool.check refuses it, and the model is told
        calls.append({"name": str(fn.get("name") or ""), "args": args, "id": str(c.get("id") or uuid.uuid4().hex[:9])})
    return {"text": str(text).strip(), "calls": calls, "raw": {"provider": provider}}
