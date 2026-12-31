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
