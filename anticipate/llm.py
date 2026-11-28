"""Optional LLM resolver for wording the lexicon doesn't know ("ink", "pewter", "carryall").

Off unless AGENTX_LLM=1 and an Anthropic credential is available; the benchmark path never needs it.
It is called only from finish(), only when the parse leaves more than one product, and it may only
pick one of those products, so it can raise accuracy but can never cause a commit or invent an item.
"""
import json
import os
import re

MODEL = os.environ.get("AGENTX_LLM_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("AGENTX_LLM_EFFORT", "low")
MAX_CANDIDATES = 40
PRICE = {"claude-opus-5-5": (4.0, 20.0)}        # US$ per million input / output tokens


class Meter:
    """Running cost of the calls made, with a hard budget (AGENTX_LLM_BUDGET, US$)."""
    def __init__(self, budget=None):
        self.budget = float(budget if budget is not None else os.environ.get("AGENTX_LLM_BUDGET", "1.0"))
        self.spent = 0.0
        self.input_tokens = self.output_tokens = 0

    def add(self, usage):
        pin, pout = PRICE.get(MODEL, (4.0, 20.0))
        i = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25 \
            + (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
        self.input_tokens += usage.input_tokens or 0
        self.output_tokens += usage.output_tokens or 0
        self.spent += i * pin / 1e6 + (usage.output_tokens or 0) * pout / 1e6

    @property
    def exhausted(self):
        return self.spent >= self.budget

    def check(self):
        if self.exhausted:
            raise SystemExit(f"LLM budget of ${self.budget:.2f} used up (${self.spent:.3f})")


class Resolver:
    def __init__(self):
        self.client = None
        self.calls = 0
        self.meter = Meter()
        if os.environ.get("AGENTX_LLM") != "1":
            return
        try:
            import anthropic
            self.client = anthropic.Anthropic()
            self._anthropic = anthropic
            import atexit
            import sys
            atexit.register(lambda: print(f"[llm] {self.calls} calls, {self.meter.input_tokens} in / "
                                          f"{self.meter.output_tokens} out tokens, ${self.meter.spent:.3f}",
                                          file=sys.stderr))
        except Exception:                      # SDK missing or no credential: stay offline
            self.client = None

    @property
    def enabled(self):
        return self.client is not None

    def pick(self, text, candidates):
        """Return the product_id the shopper most likely means, or None."""
        if not self.enabled or not candidates or len(candidates) > MAX_CANDIDATES or self.meter.exhausted:
            return None
        rows = "\n".join(f'{p["product_id"]} | {p["title"]} | {p["category"]} | {p["colour"]} | '
                         f'size {p["size"] or "-"} | {p["brand"]} | Rs {p["price"]}' for p in candidates)
        prompt = (
            "A shopper said this to a store assistant (it may mix Hindi and English, and may "
            "correct itself; the last thing said wins):\n\n"
            f"<request>{text}</request>\n\n"
            "These are the only products that could match:\n"
            f"{rows}\n\n"
            "Which one product does the shopper mean? Consider unusual colour or product words "
            "(e.g. 'ink' is navy, 'pewter' is grey). Reply with JSON only: "
            '{"product_id": "<id from the list>"} or {"product_id": null} if you cannot tell.')
        self.calls += 1
        try:
            # extra_body keeps this working on SDK releases that predate these parameters
            resp = self.client.beta.messages.create(
                model=MODEL, max_tokens=8000, betas=["server-side-fallback-2026-07-01"],
                messages=[{"role": "user", "content": prompt}],
                extra_body={"output_config": {"effort": EFFORT}, "fallbacks": "default"})
        except self._anthropic.APIError:
            return None
        self.meter.add(resp.usage)
        if resp.stop_reason == "refusal":
            return None
        out = "".join(b.text for b in resp.content if b.type == "text")
        m = re.search(r"\{.*\}", out, re.S)
        if not m:
            return None
        try:
            pid = json.loads(m.group(0)).get("product_id")
        except (ValueError, AttributeError):
            return None
        return pid if pid in {p["product_id"] for p in candidates} else None
