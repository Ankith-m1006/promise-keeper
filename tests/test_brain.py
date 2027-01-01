import json
import os
import tempfile
import unittest
from unittest import mock

os.environ["PK_FAKE"] = "1"
from pk import brain, config, gateway, ledger  # noqa: E402

GEMINI = "POST /v1beta/models/gemini-3.8-flash:generateContent"
TOOLS = [{"name": "look", "about": "Look", "params": {"q": "words", "n": "how many"}, "optional": ["n"]},
         {"name": "ping", "about": "No arguments", "params": {}}]


class Brain(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        for p in (mock.patch.dict(gateway._BASES, {}, clear=True), mock.patch.dict(gateway._DOWN, {}, clear=True),
                  mock.patch.dict(gateway.SETUP, {}, clear=True), mock.patch.dict(gateway.TABLES, {}, clear=True),
                  mock.patch.object(brain, "_sleep", self.slept)):
            p.start()
            self.addCleanup(p.stop)
        gateway.SENT.clear()
        self.waits = []

    def slept(self, s):
        self.waits.append(s)

    def on(self, provider, key=None, reply=None):
        gateway._BASES[provider] = "http://x"
        if key:
            gateway.TABLES[provider] = {key: reply}

    def set(self, **kw):
        cfg = config.load()
        cfg.update(kw)
        config.save(cfg)

    def test_gemini_round_trip_gives_the_signed_turn_back_untouched(self):
        parts = [{"functionCall": {"id": "f1", "name": "look", "args": {"q": "a"}}, "thoughtSignature": "SIG"},
                 {"functionCall": {"name": "ping", "args": {}}}]
        self.on("gemini", GEMINI, {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}]})
        msgs = [{"role": "system", "text": "be good"}, {"role": "user", "text": "hi"}]
        r = brain.chat(msgs, TOOLS)
        self.assertEqual([(c["name"], c["args"]) for c in r["calls"]], [("look", {"q": "a"}), ("ping", {})])
        body = gateway.SENT[-1][3]
        self.assertEqual(body["systemInstruction"], {"parts": [{"text": "be good"}]})
        self.assertEqual(body["contents"], [{"role": "user", "parts": [{"text": "hi"}]}])
        self.assertEqual(body["generationConfig"]["thinkingConfig"], {"thinkingLevel": "low"})
        d = body["tools"][0]["functionDeclarations"]
        self.assertEqual(d[0]["parameters"]["required"], ["q"])
        self.assertNotIn("parameters", d[1])

        msgs += [{"role": "assistant", "text": r["text"], "calls": r["calls"], "raw": r["raw"]}]
        msgs += [{"role": "tool", "id": c["id"], "name": c["name"], "text": "ok " + c["name"]} for c in r["calls"]]
        gateway.TABLES["gemini"][GEMINI] = {"candidates": [{"content": {"parts": [
            {"text": "thinking...", "thought": True}, {"text": "All done."}]}}]}
        r = brain.chat(msgs, TOOLS)
        self.assertEqual((r["text"], r["calls"]), ("All done.", []))
        sent = gateway.SENT[-1][3]["contents"]
        self.assertEqual(sent[1], {"role": "model", "parts": parts})
        self.assertEqual(sent[2], {"role": "user", "parts": [
            {"functionResponse": {"id": "f1", "name": "look", "response": {"result": "ok look"}}},
            {"functionResponse": {"name": "ping", "response": {"result": "ok ping"}}}]})

    def test_a_turn_from_another_model_gets_the_documented_stand_in_signature(self):
        _, body = brain._gemini_request([{"role": "assistant", "text": "", "raw": {"provider": "mistral"}, "calls": [
            {"name": "look", "args": {}, "id": "x"}, {"name": "ping", "args": {}, "id": "y"}]}], [], "gemini-3.8-flash")
        self.assertEqual([p.get("thoughtSignature") for p in body["contents"][0]["parts"]], [brain.SKIP_SIGNATURE, None])

    def test_openai_shape(self):
        self.on("mistral", "POST /v1/chat/completions", {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "abc", "type": "function", "function": {"name": "look", "arguments": '{"q": "a"}'}},
            {"id": "bad", "type": "function", "function": {"name": "look", "arguments": "{oops"}}]}}]})
        r = brain.chat([{"role": "user", "text": "hi"}], TOOLS)
        self.assertEqual(r["calls"][0], {"name": "look", "args": {"q": "a"}, "id": "abc"})
        self.assertNotIn("q", r["calls"][1]["args"])
        gateway.TABLES["mistral"]["POST /v1/chat/completions"] = {"choices": [{"message": {"content": [{"type": "text", "text": "hey"}]}}]}
        r = brain.chat([{"role": "user", "text": "hi"}, {"role": "assistant", "text": "", "calls": r["calls"], "raw": r["raw"]},
                        {"role": "tool", "id": "abc", "name": "look", "text": "found"}], TOOLS)
        self.assertEqual(r["text"], "hey")
        body = gateway.SENT[-1][3]
        self.assertEqual(json.loads(body["messages"][1]["tool_calls"][0]["function"]["arguments"]), {"q": "a"})
        self.assertEqual(body["messages"][2], {"role": "tool", "tool_call_id": "abc", "content": "found"})
        self.assertEqual(body["model"], "mistral-large-latest")

    def test_base_paths_and_openai_needs_reasoning_off(self):
        for p, path in {"cerebras": "/v1/chat/completions", "together_ai": "/v1/chat/completions", "openai": "/v1/chat/completions",
                        "fireworks": "/inference/v1/chat/completions", "deepinfra": "/v1/openai/chat/completions"}.items():
            gateway._BASES.clear()
            self.on(p, "POST " + path, {"choices": [{"message": {"content": "hi"}}]})
            self.assertEqual(brain.chat([{"role": "user", "text": "x"}], TOOLS)["text"], "hi")
            self.assertEqual(gateway.SENT[-1][:3], (p, "POST", path))
            self.assertEqual(gateway.SENT[-1][3].get("reasoning_effort"), "none" if p == "openai" else None)

    def test_who_answers(self):
        with self.assertRaises(brain.NoBrain) as e:
            brain.choose()
        self.assertIn("https://fly.io/", str(e.exception))
        self.on("cerebras")
        self.assertEqual(brain.choose(), "cerebras")
        self.on("gemini")
        self.assertEqual(brain.choose(), "gemini")
        self.set(brain="cerebras")
        self.assertEqual(brain.choose(), "cerebras")
        self.set(brain="mistral")
        with self.assertRaises(brain.NoBrain):
            brain.choose()
        self.set(brain="clippy")
        with self.assertRaises(brain.BrainError):
            brain.choose()

    def test_model_can_be_changed(self):
        self.set(brain_model={"gemini": "gemini-3.5-flash-lite"})
        self.assertEqual(brain.model_for("gemini"), "gemini-3.5-flash-lite")
        self.assertEqual(brain.model_for("mistral"), "mistral-large-latest")
        self.set(brain_model="../../evil")
        with self.assertRaises(brain.BrainError):
            brain.model_for("gemini")

    def test_busy_is_tried_again_and_a_refusal_is_not(self):
        codes = [429, 503]

        def flaky(body):
            if codes:
                raise gateway.HTTPError(codes.pop(0), "busy")
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        backup = GEMINI.replace(brain.GEMINI_MODEL, brain.GEMINI_BACKUP)
        self.on("gemini", GEMINI, flaky)
        gateway.TABLES["gemini"][backup] = flaky
        budget = brain.Budget()
        self.assertEqual(brain.chat([{"role": "user", "text": "x"}], [], budget)["text"], "ok")
        self.assertEqual((self.waits, budget.left), ([1, 3], brain.PER_RUN - 3))
        self.assertEqual([f"{m} {p}" for _, m, p, _ in gateway.SENT], [GEMINI, GEMINI, backup])
        for code, tries, says in ((429, 3, "rate limit"), (500, 3, "trouble"), (400, 1, "refused")):
            gateway.SENT.clear()
            codes[:] = [code] * 5
            with self.assertRaisesRegex(brain.BrainError, says):
                brain.chat([{"role": "user", "text": "x"}], [])
            self.assertEqual(len(gateway.SENT), tries)

    def test_a_model_the_owner_chose_is_never_swapped(self):
        self.set(brain_model="gemini-3.6-flash")
        chosen = GEMINI.replace(brain.GEMINI_MODEL, "gemini-3.6-flash")

        def busy(body):
            raise gateway.HTTPError(503, "busy")
        self.on("gemini", chosen, busy)
        with self.assertRaisesRegex(brain.BrainError, "trouble"):
            brain.chat([{"role": "user", "text": "x"}], [])
        self.assertEqual([f"{m} {p}" for _, m, p, _ in gateway.SENT], [chosen] * 3)

    def test_blocked_or_empty_reply_is_said_plainly(self):
        self.on("gemini", GEMINI, {"promptFeedback": {"blockReason": "SAFETY"}})
        with self.assertRaisesRegex(brain.BrainError, "SAFETY"):
            brain.chat([{"role": "user", "text": "x"}], [])
        gateway.TABLES["gemini"] = {}
        with self.assertRaisesRegex(brain.BrainError, "empty"):
            brain.chat([{"role": "user", "text": "x"}], [])

    def test_daily_cap(self):
        self.on("gemini", GEMINI, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        self.set(brain_daily=2)
        for _ in range(2):
            brain.chat([{"role": "user", "text": "x"}], [])
        with self.assertRaises(brain.Cap):
            brain.chat([{"role": "user", "text": "x"}], [])
        self.assertEqual(len(gateway.SENT), 2)
        with open(ledger.path("brain.json"), "w") as f:
            json.dump({"day": "2020-01-01", "calls": 999}, f)  # yesterday's count is over
        brain.chat([{"role": "user", "text": "x"}], [])

    def test_the_connector_tells_where_to_set_it_up(self):
        """One list answers for every app, and it is asked once."""
        gateway._BASES.clear()
        listed = json.dumps({"connections": [{"provider": "github", "gateway_base_url": "http://gw/github/"}],
                             "available": [{"provider": "gemini", "setup_url": "https://fly.io/dashboard/o/new?type=gemini"},
                                           {"provider": "groq", "setup_url": "https://evil.example/x"}]})
        with mock.patch.dict(gateway._LIST, {"at": None, "up": {}}), \
                mock.patch.object(gateway.subprocess, "run", return_value=mock.Mock(stdout=listed)) as run:
            self.assertEqual(gateway.base("github"), "http://gw/github")
            for p in ("gemini", "groq", "slack"):
                with self.assertRaises(gateway.NotConnected):
                    gateway.base(p)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(brain.NoBrain().link, "https://fly.io/dashboard/o/new?type=gemini")
        self.assertNotIn("evil", gateway.setup_url("groq"))
