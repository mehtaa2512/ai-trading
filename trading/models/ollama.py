"""Send structured review requests to local Ollama."""
import json
from copy import deepcopy
from dataclasses import dataclass
from http.client import HTTPConnection

from . import prompts


SCHEMA = {
    "type": "object", "required": ["reviews"], "additionalProperties": False,
    "properties": {"reviews": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["symbol", "action", "score", "reason"],
        "properties": {
            "symbol": {"type": "string"},
            "action": {"enum": ["BUY", "WAIT", "HOLD", "SELL"]},
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "reason": {"type": "string"},
        },
    }}},
}

RESEARCH_SCHEMA = deepcopy(SCHEMA)
_item = RESEARCH_SCHEMA["properties"]["reviews"]["items"]
_item["properties"].update({
    "sentiment": {"enum": ["positive", "negative", "mixed", "neutral", "unknown"]},
    "citation": {"type": "integer", "minimum": 0, "maximum": 5},
    "research": {"type": "string"},
    "priority": {"type": "integer", "minimum": 0, "maximum": 5},
})
_item["required"] = list(_item["properties"])

DAILY_FIELDS = ("observation", "limitations", "replay_check")
DAILY_SCHEMA = {"type": "object", "additionalProperties": False,
                "required": list(DAILY_FIELDS),
                "properties": {k: {"type": "string"} for k in DAILY_FIELDS}}


@dataclass(frozen=True)
class Ollama:
    name: str = "qwen4:latest"

    def plan(self, evidence, definitions):
        # Do not let untrusted news text influence tool dispatch.
        summary = {s: {k: row[k] for k in ("held", "change_bps", "signals")} |
                   {"has_news": bool(row.get("headlines"))} for s, row in evidence.items()}
        msg = self.chat(prompts.PLAN, summary, 512, tools=definitions)
        return msg.get("tool_calls", [])

    def review(self, evidence, *, trace=None):
        research = any("headlines" in o for o in evidence.values())
        prompt = prompts.DECISION + (prompts.RESEARCH if research else "")
        if trace:
            prompt += prompts.TOOL_CONTEXT
            evidence = dict(observations=evidence, tool_results=trace)
        return self.generate(prompt, RESEARCH_SCHEMA if research else SCHEMA, evidence, 2400)

    def evaluate_day(self, evidence):
        return self.generate(prompts.DAILY, DAILY_SCHEMA, evidence, 600)

    def generate(self, prompt, schema, evidence, limit):
        message = self.chat(prompt, evidence, limit, format=schema)
        if message.get("tool_calls"):
            raise ValueError("Unexpected second tool round")
        return json.loads(message["content"])

    def chat(self, prompt, evidence, limit, **options):
        payload = json.dumps(evidence, ensure_ascii=False)
        if len(payload.encode()) > 19500:
            raise ValueError("Oversized model input")
        body = json.dumps({
            "model": self.name, "stream": False, "think": False,
            **options, "options": {"temperature": 0, "num_predict": limit,
                            "num_ctx": 12288},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": payload}],
        })
        conn = HTTPConnection("127.0.0.1", 11434, timeout=120)
        try:
            conn.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Ollama HTTP {response.status}")
            data = json.load(response)
            if not data.get("done") or data.get("done_reason") == "length":
                raise ValueError("Incomplete model response")
            return data["message"]
        finally:
            conn.close()
