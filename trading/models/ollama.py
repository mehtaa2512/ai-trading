"""Send structured review requests to local Ollama."""
import json
from dataclasses import dataclass
from http.client import HTTPConnection

from . import prompts, structured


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
        return structured.tool_plan(self.generate, prompts.PLAN, summary, definitions)

    def review(self, evidence, *, trace=None):
        if any("headlines" in o for o in evidence.values()):
            prompt = prompts.DECISION + prompts.RESEARCH + prompts.TOOL_CONTEXT
            if any("leader_context" in row for row in evidence.values()):
                prompt = prompts.LEADER_CONTEXT
            elif any("hour_gain_bps" in row for row in evidence.values()):
                prompt += prompts.LEADERSHIP
            return structured.research_review(
                self.generate, prompt,
                evidence, trace, SCHEMA["properties"]["reviews"]["items"])
        return self.generate(prompts.DECISION, SCHEMA, evidence, 2400)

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

    def propose_experiment(self, prompt, schema, evidence):
        return self.generate(prompt, schema, evidence, 400)
