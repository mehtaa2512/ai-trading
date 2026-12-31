"""Load paper credentials only in the worker."""
import os
from pathlib import Path


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_paper_keys(path=ENV_FILE):
    """Read only allowlisted literal values, without executing shell syntax."""
    keys = ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY")
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            name, value = name.strip(), value.strip()
            if sep and name in (*keys, "TRADING_FMP", "FMP_API_KEY"):
                if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                    value = value[1:-1]
                values[name] = value
    for name in ("TRADING_FMP", "FMP_API_KEY"):
        if values.get(name):
            os.environ.setdefault(name, values[name])
    if all(os.getenv(k) for k in keys):
        return
    if not all(values.get(k) for k in keys):
        raise SystemExit("Fill in both Alpaca paper keys in .env. See .env.example.")
    os.environ.update({k: values[k] for k in keys})
