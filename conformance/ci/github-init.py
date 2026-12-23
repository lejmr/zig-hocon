"""The suite in another parser's GitHub Actions, as the fewest files that do it.

    python3 conformance/ci/github-init.py --into ../their-parser [--build CMD] [--version X.Y.Z] -- ./ci/hocon-adapter.sh

Writes, in the repository --into names:

  .github/workflows/hocon-conformance.yml
        their parser on the suite through the GitHub Action: against the spec,
        failing only on a case that passed in the baseline and fails now, and
        against lightbend/config beside it in the job summary and the badge.
        `@conformance-latest`, or `@conformance-vX.Y.Z` with --version.
  ci/hocon-conformance.spec.json
        the baseline: the suite run on the parser now, with the command given.

The command after `--` is their adapter, run from --into (the parser built,
as --build builds it in CI). Without one, ci/hocon-adapter.sh is written from
adapters/example.sh, to be pointed at their parser; run this again with it.
Existing files are left alone unless --force. --only measures the cases whose
path has the text, to try it out; the workflow runs them all.

Needs python3 and a POSIX shell, as run.sh does.
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
SUITE = HERE.parent
ADAPTER = "ci/hocon-adapter.sh"
BASELINE = "ci/hocon-conformance.spec.json"
WORKFLOW = ".github/workflows/hocon-conformance.yml"


def workflow(command, ref, build=None):
    """The workflow file. Values go in as JSON strings, which YAML reads as they are."""
    q = json.dumps
    lines = [
        "name: HOCON conformance",
        "",
        "# This parser on the HOCON conformance suite, {}:".format(
            "its newest release" if ref == "conformance-latest" else "release " + ref[len("conformance-v"):]),
        "# https://github.com/lejmr/zig-hocon/tree/main/conformance",
        "# Fails on a case that passed in {} and fails now; the job".format(BASELINE),
        "# summary shows the score against the spec and against lightbend/config.",
        "on: [push, pull_request]",
        "",
        "jobs:",
        "  hocon:",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v7",
    ]
    if build:
        lines.append("      - run: " + q(build))
    lines += [
        "      - uses: lejmr/zig-hocon/conformance@" + ref,
        "        id: spec",
        "        with:",
        "          command: " + q(command),
        "          baseline: " + BASELINE,
        "      - uses: lejmr/zig-hocon/conformance@" + ref,
        "        if: ${{ !cancelled() && steps.spec.outputs.report != '' }}",
        "        with:",
        "          command: " + q(command),
        "          mode: java",
        "          min-percent: 0",
        "          badge-spec: ${{ steps.spec.outputs.report }}",
    ]
    return "\n".join(lines) + "\n"


def write(path, text, force):
    if path.exists() and not force:
        print("kept      {} (there already; --force replaces it)".format(path))
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print("wrote     {}".format(path))
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    command = argv[argv.index("--") + 1:] if "--" in argv else []
    options = argv[:argv.index("--")] if "--" in argv else argv
    p = argparse.ArgumentParser(usage=__doc__.split("\n\n")[1].strip())
    p.add_argument("--into", default=".")
    p.add_argument("--build")
    p.add_argument("--version")
    p.add_argument("--only")
    p.add_argument("--force", action="store_true")
    args = p.parse_args(options)

    if args.version and not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        p.error("--version is a release like 1.0.0, or left out for conformance-latest")
    ref = "conformance-v" + args.version if args.version else "conformance-latest"
    into = pathlib.Path(args.into).resolve()
    if not into.is_dir():
        p.error("--into {} is not a directory".format(into))

    if not command:
        adapter = into / ADAPTER
        if write(adapter, (SUITE / "adapters" / "example.sh").read_text(), args.force):
            adapter.chmod(0o755)
        print("\nnext: point {} at the parser, check it with\n  sh {} --text -- ./{}\nthen run this again with -- ./{}".format(
            ADAPTER, SUITE / "run.sh", ADAPTER, ADAPTER))
        return 0

    write(into / WORKFLOW, workflow(" ".join(map(quote, command)), ref, args.build), args.force)

    baseline = into / BASELINE
    if baseline.exists() and not args.force:
        print("kept      {} (there already; --force measures it again)".format(baseline))
        return 0
    run = ["sh", str(SUITE / "run.sh"), "--spec"] + (["--only", args.only] if args.only else []) + ["--"] + command
    print("measuring the baseline: {}".format(" ".join(run)))
    done = subprocess.run(run, cwd=into, stdout=subprocess.PIPE)
    if done.returncode > 1 or not done.stdout.strip():
        print("run.sh stopped with exit {}: the adapter does not run from {}".format(done.returncode, into), file=sys.stderr)
        return 2
    baseline.parent.mkdir(parents=True, exist_ok=True)
    baseline.write_bytes(done.stdout)
    report = json.loads(done.stdout)
    print("wrote     {}: {}/{} against the spec".format(baseline, report["passed"], report["total"]))
    return 0


def quote(word):
    """A word as a shell reads it back, the way the action splits `command`."""
    return word if re.fullmatch(r"[\w@%+=:,./-]+", word) else "'" + word.replace("'", "'\\''") + "'"


if __name__ == "__main__":
    sys.exit(main())
