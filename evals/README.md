# Test conversations

Shopping requests in plain words, sent to a real model that has this server's tools and nothing else. The server runs
its real code against a made-up HKTVmall (`shop.py`): no request leaves the computer except to the model. Each case checks
what ended up in the basket, which tools were called, and what the person was told.

```bash
uv run python evals/run.py                       # every case, Claude Haiku
uv run python evals/run.py --model sonnet milk   # another model, only the cases whose name contains "milk"
```

It needs a signed-in [Claude Code](https://claude.com/claude-code) (`claude`) and runs eight conversations at a time (`--jobs`). A
model does not answer the same way every time: read a failure before calling it a regression, and repeat it with
`--repeat 3`. A new case is worth
keeping only if it fails when the behaviour it is about is broken. Run it before a release that changes a tool, a tool's text or a result.

`uv run python evals/live_search.py` is the other half: sixty everyday searches against the real HKTVmall, as a guest and
without a model. It fails when "cheapest" is not the cheapest and lists what gets no unit price or a warning. Six paced
requests, and nothing is kept. Run it after changing `deals.py` or `units.py`.

To see whether a case notices a broken behaviour, break it in a copy and run the copy's code: the server is started in a
temporary directory, so the path has to be absolute.

```bash
cp -r src tests evals pyproject.toml /tmp/broken/ && cd /tmp/broken   # then edit src/
PYTHONPATH=/tmp/broken/src /path/to/repo/.venv/bin/python evals/run.py --repeat 5 "never pays"
```
