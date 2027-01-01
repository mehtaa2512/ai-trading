"""Constrain local research choices before validating the returned verdicts."""
from copy import deepcopy

from trading.agents.tools import MAX_CALLS


class InvalidToolPlan(ValueError):
    """Planner output violated the allowed menu or batch limit."""


class InvalidResearchReview(ValueError):
    """The model did not return one evidence-bound object per ticker."""


def object_schema(properties):
    return {"type": "object", "additionalProperties": False,
            "required": list(properties), "properties": properties}


def tool_plan(generate, prompt, summary, definitions):
    menu = {}
    descriptions = {}
    for spec in definitions:
        fn = spec["function"]
        name = fn["name"]
        descriptions[name] = fn["description"]
        symbol = fn["parameters"]["properties"].get("symbol")
        for ticker in symbol["enum"] if symbol else [None]:
            key = name if ticker is None else f"{name}:{ticker}"
            args = {} if ticker is None else {"symbol": ticker}
            menu[key] = {"function": {"name": name, "arguments": args}}
    schema = object_schema({"requests": {"type": "array", "minItems": 1,
        "maxItems": MAX_CALLS, "items": {"type": "string", "enum": list(menu)}}})
    result = generate(prompt, schema, dict(shortlist=summary, choices=list(menu),
                                           descriptions=descriptions), 256)
    if not isinstance(result, dict) or set(result) != {"requests"}:
        raise InvalidToolPlan("Invalid research plan")
    keys = result["requests"]
    if (not isinstance(keys, list) or not 1 <= len(keys) <= MAX_CALLS or
            any(not isinstance(k, str) or k not in menu for k in keys)):
        raise InvalidToolPlan("Invalid research requests")
    return [menu[k] for k in dict.fromkeys(keys)]


def research_review(generate, prompt, evidence, trace, item):
    fields = {}
    for symbol, row in evidence.items():
        props = deepcopy(item["properties"])
        del props["symbol"]
        props["action"]["enum"] = ["HOLD", "SELL"] if row["held"] else ["BUY", "WAIT"]
        choices = ["unknown:0"] + [
            f"{tone}:{i}" for i in range(1, len(row["headlines"])+1)
            for tone in ("positive", "negative", "neutral", "mixed")]
        props["news"] = {"type": "string", "enum": choices}
        props["research"] = ({"type": "string", "minLength": 1, "maxLength": 300}
                             if row["headlines"] else {"enum": ["No relevant headline"]})
        props["reason"].update(minLength=1, maxLength=500)
        props["priority"] = {"type": "integer", "minimum": 0, "maximum": 5}
        fields[symbol] = object_schema(props)
    payload = dict(observations=evidence, tool_results=trace or [])
    result = generate(prompt, object_schema(fields), payload, 2400)
    if not isinstance(result, dict) or result.keys() != fields.keys():
        raise InvalidResearchReview("Incomplete review")
    rows = []
    for symbol, schema in fields.items():
        data = result[symbol]
        if (not isinstance(data, dict) or data.keys() != schema["properties"].keys()
                or data["news"] not in schema["properties"]["news"]["enum"]):
            raise InvalidResearchReview("Invalid research evidence")
        row = dict(data)
        tone, index = row.pop("news").split(":")
        rows.append(dict(row, symbol=symbol, sentiment=tone, citation=int(index)))
    return {"reviews": rows}
