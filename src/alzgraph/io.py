"""Small helpers: JSON files, timestamps, logging."""
import datetime
import json
from pathlib import Path


def log(msg=""):
    print(msg, flush=True)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj, indent=2):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
