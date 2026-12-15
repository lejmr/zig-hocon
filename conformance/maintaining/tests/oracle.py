"""A test adapter that answers from the case's own sidecar: what the suite
expects, so a run with it scores 100 %. `--fail <text>` gets every case whose
path contains <text> wrong, to see a failure reported."""

import json
import pathlib
import sys

args = sys.argv[1:]
if args == ["--version"]:
    print("oracle 1.0")
    sys.exit(0)
fail = None
if args[0] == "--fail":
    fail, args = args[1], args[2:]
case = pathlib.Path(args[0])
meta = json.loads(case.with_suffix(".json").read_text())
if fail and fail in str(case):
    print(json.dumps({"wrong": True}))
    sys.exit(0)
if "error" in meta:
    sys.exit(1)
print(json.dumps(meta["expect"]))
