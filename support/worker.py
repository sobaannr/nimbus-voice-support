"""Killable model process: no approval credentials or action capability."""
import json
import sys
from pathlib import Path
from .llm import solve

if __name__ == "__main__":
    request = json.loads(sys.stdin.read())
    result, review = solve(request["context"],request["mode"],request["ticket"],request["run"])
    Path(sys.argv[1]).write_text(json.dumps({"draft":result,"crew":review}),encoding="utf-8")
