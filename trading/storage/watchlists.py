"""Archive both screens independently of portfolio journals."""
import json


def load(root, day, stage):
    path = root / "watchlists" / f"{day}-{stage}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if data["day"] != day or data["stage"] != stage:
        raise ValueError("Mismatched watchlist")
    return data


def save(root, result):
    folder = root / "watchlists"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{result['day']}-{result['stage']}.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, indent=2))
    temp.replace(path)


def revisions(screen):
    """Older archives contain just the single confirmed selection."""
    return [*screen.get("previous", []), {k: v for k, v in screen.items() if k != "previous"}]


def rotation(screen):
    prior = set()
    for item in revisions(screen):
        names = {r["symbol"] for r in item["stocks"]}
        yield {"Active ET": item.get("activated_at", item["as_of"])[:19],
               "Added": ", ".join(sorted(names-prior)), "Removed": ", ".join(sorted(prior-names)),
               "Eligible": item["eligible"], "Bars requested": item.get("bar_requests"),
               "Recent RVOL": item.get("rvol_coverage"), "VWAP": item.get("vwap_coverage"),
               "News available": item.get("news_available")}
        prior = names
