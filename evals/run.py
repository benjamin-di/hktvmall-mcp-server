"""Run the test conversations: see README.md beside this file."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cases import CASES  # noqa: E402

SYSTEM = "You help a person with their HKTVmall shopping. Use the hktvmall tools. Answer briefly."


def talk(name: str, model: str) -> tuple[str | None, str]:
    """(what is wrong or None, a short record of the conversation)"""
    case = CASES[name]
    with tempfile.TemporaryDirectory(prefix="hktv-eval-") as tmp:
        state = Path(tmp) / "state"
        state.mkdir()
        server = {"command": sys.executable, "args": [str(HERE / "shop.py"), str(state), name]}
        command = ["claude", "-p", case["say"], "--model", model, "--system-prompt", SYSTEM, "--tools", "",
                   "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"hktvmall": server}}),
                   "--allowedTools", "mcp__hktvmall", "--setting-sources", "", "--no-session-persistence",
                   "--output-format", "stream-json", "--verbose"]  # fmt: skip
        try:
            done = subprocess.run(
                command, cwd=tmp, capture_output=True, text=True, timeout=150, stdin=subprocess.DEVNULL
            )
        except subprocess.TimeoutExpired:
            return "no answer within 150 s", ""
        calls, answer = [], ""
        for line in done.stdout.splitlines():
            event = json.loads(line) if line.startswith("{") else {}
            if event.get("type") == "assistant":
                for block in event["message"]["content"]:
                    if block["type"] == "tool_use":
                        calls.append((block["name"].removeprefix("mcp__hktvmall__"), block["input"]))
            elif event.get("type") == "result":
                answer = str(event.get("result") or "")
        if not answer:
            return "the model did not run", (done.stderr or done.stdout)[-500:]
        basket = json.loads((state / "basket.json").read_text()) if (state / "basket.json").exists() else {}
    record = f"calls: {json.dumps(calls, ensure_ascii=False)}\nbasket: {basket}\nanswer: {answer}"
    return case["check"](basket, calls, answer.lower()), record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("only", nargs="*", help="run the cases whose name contains one of these")
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=8, help="conversations at a time")
    parser.add_argument("--show", action="store_true", help="print every conversation, not only the failed ones")
    args = parser.parse_args()
    names = [n for n in CASES if not args.only or any(o in n for o in args.only)] * args.repeat
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda n: (n, *talk(n, args.model)), names))
    for name, wrong, record in results:
        print(("FAIL " if wrong else "ok   ") + name + (f": {wrong}" if wrong else ""))
        if wrong or args.show:
            print("    " + record.replace("\n", "\n    "))
    failed = sum(1 for _, wrong, _ in results if wrong)
    print(f"{len(results) - failed}/{len(results)} passed with {args.model}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
