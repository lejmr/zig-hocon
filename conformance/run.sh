#!/bin/sh
# Run any HOCON parser against the conformance suite and print the result as JSON.
#
#   conformance/run.sh -- ./my-parser
#   conformance/run.sh --java -- python3 parse.py
#   conformance/run.sh --only substitutions -- ./my-parser > result.json
#   conformance/run.sh --impl my-parser --version 0.4.1 -- ./my-parser
#   conformance/run.sh --text -- ./my-parser            # read it instead of uploading it
#
# Needs a POSIX shell and python3. Nothing else, and nothing from outside this
# directory — the suite travels on its own.
#
# The result names the implementation and its version, because a score without
# them is not a fact about anything. If --version is not given, the command is
# asked for one with `<command> --version`; a command that does not answer is
# recorded as "unknown".
#
# The contract your command must satisfy, and nothing more:
#
#   <command> <path-to-.conf>
#     exit 0  — print the parsed config as compact JSON on stdout
#     exit !0 — the input is rejected; stdout is ignored, stderr is yours
#
# Substitutions must be resolved. Key order does not matter. Whitespace in the
# JSON does not matter. Anything your command prints on stderr is left alone, so
# it can log freely.
#
# A case that includes other files is a directory: you are handed
# <case>/main.conf and its includes sit beside it, so resolve them relative to
# the file. A case that needs environment variables gets them set in your
# command's environment before it runs. Besides those your command gets PATH and
# HOME and nothing else, so the shell this runs in cannot change a score: what
# it needs beyond that, a PYTHONPATH say, it sets itself.
#
# A case your command does not finish in 30 seconds (--timeout) is stopped and
# fails, also where the input should be rejected.
#
# Exits 0 when every case passes, 1 when one fails, 2 when the command does not
# run: it is not found, or in a run of the whole suite it prints JSON for none
# of the cases that have a value. That is no score, though every case that must
# be rejected would count as passed.
#
# Modes:
#   --spec (default)  score against what the HOCON specification requires
#   --java            score against what typesafe/config does, on the rows where
#                     the two disagree — compatibility with the JVM world rather
#                     than conformance; see conformance/maintaining/PROCESS.md
#   --java-version V  which typesafe/config --java scores against: 1.4.9 (the
#                     default, the latest release) or a later one, e.g. main.
#                     Rows a newer typesafe/config fixed say so in `java_since`
set -eu

MODE=spec
JAVA_VERSION=1.4.9
FORMAT=json
TIMEOUT=30
ONLY=
IMPL=
VERSION=
DIR=$(cd "$(dirname "$0")" && pwd)/suite

# the comment this file starts with
usage() { sed -n '2,/^set -eu/p' "$0" | sed -e '$d' -e 's/^# \{0,1\}//'; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --mode) MODE=$2; shift 2 ;;
        --spec) MODE=spec; shift ;;
        --java) MODE=java; shift ;;
        --java-version) MODE=java; JAVA_VERSION=$2; shift 2 ;;
        --only) ONLY=$2; shift 2 ;;
        --text) FORMAT=text; shift ;;
        --timeout) TIMEOUT=$2; shift 2 ;;
        --impl) IMPL=$2; shift 2 ;;
        --version) VERSION=$2; shift 2 ;;
        --dir)  DIR=$2; shift 2 ;;
        -h|--help) usage 0 ;;
        --) shift; break ;;
        *) echo "unknown option: $1" >&2; usage 1 >&2 ;;
    esac
done

[ $# -gt 0 ] || { echo "no command given" >&2; usage 1 >&2; }
case "$MODE" in spec|java) ;; *) echo "mode must be spec or java" >&2; exit 1 ;; esac
case "$TIMEOUT" in ''|*[!0-9]*|0) echo "--timeout takes whole seconds, 1 or more" >&2; exit 1 ;; esac
[ -d "$DIR" ] || { echo "no suite at $DIR" >&2; exit 1; }

# the last word names the thing better than the first: `oracle.sh hocon-py` is
# pyhocon, not an adapter, and `python3 parse.py` is parse.py
for word in "$@"; do :; done
[ -n "$IMPL" ] || IMPL=$(basename "$word")
[ -n "$VERSION" ] || VERSION=$("$@" --version </dev/null 2>/dev/null | head -1) || true
[ -n "$VERSION" ] || VERSION=unknown

# Results go to a temp file as NUL-delimited records, so a config file containing
# newlines or quotes cannot corrupt the stream.
RESULTS=$(mktemp)
trap 'rm -f "$RESULTS" "$RESULTS.timeout"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Runs a command with a time limit, and stops all it started when that is up:
# macOS ships no timeout(1). Leaves <marker> behind when it had to.
LIMITED='import os, signal, sys
seconds, marker, command = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
pid = os.fork()
if pid == 0:
    os.setsid()
    os.execvp(command[0], command)
def stop(number, _):
    if number == signal.SIGALRM: open(marker, "w").close()
    try: os.killpg(pid, signal.SIGKILL)
    except OSError: os.kill(pid, signal.SIGKILL)
    os._exit(124 if number == signal.SIGALRM else 128 + number)
for number in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM): signal.signal(number, stop)
signal.alarm(seconds)
status = os.waitpid(pid, 0)[1]
os._exit(os.WEXITSTATUS(status) if os.WIFEXITED(status) else 128 + os.WTERMSIG(status))'
count=0

# A case is <name>.conf beside <name>.json, or <name>/main.conf beside main.json;
# any other .conf inside such a directory is a fixture the case includes.
for case_file in $(find "$DIR" -name '*.conf' | sort); do
    [ -z "$ONLY" ] || case "$case_file" in *"$ONLY"*) ;; *) continue ;; esac
    [ -f "${case_file%.conf}.json" ] || continue
    # a .conf beside main.conf is a fixture, whatever else sits next to it
    case "$case_file" in */main.conf) ;; *) [ -f "$(dirname "$case_file")/main.conf" ] && continue ;; esac

    # a case may ask for environment variables; they are set for the adapter only,
    # and they are all it gets besides what an adapter needs to run, so the
    # shell this runs in cannot change a score
    # ponytail: values with whitespace are refused rather than quoted — none needs it
    vars=
    if grep -q '"env"' "${case_file%.conf}.json"; then
        vars=$(python3 -c 'import json,sys
for k, v in json.load(open(sys.argv[1])).get("env", {}).items():
    if any(c.isspace() for c in k + v): sys.exit("env value with whitespace in " + sys.argv[1])
    print(k + "=" + v)' "${case_file%.conf}.json") || exit 1
    fi
    # a directory case that names @CASE_DIR@ runs from a copy where it is that
    # copy's absolute directory (suite.materialize)
    run_file=$case_file
    case "$case_file" in */main.conf)
        if grep -rqF '@CASE_DIR@' "$(dirname "$case_file")"; then
            run_file=$(python3 -c 'import pathlib, sys; sys.path.insert(0, sys.argv[1]); import suite; print(suite.materialize(pathlib.Path(sys.argv[2]), cleanup=False))' "$DIR/../maintaining" "$case_file")
        fi ;;
    esac
    if out=$(python3 -IS -c "$LIMITED" "$TIMEOUT" "$RESULTS.timeout" env -i PATH="$PATH" HOME="$HOME" ${HOCON_BIN:+HOCON_BIN="$HOCON_BIN"} ${HOCON_JAVA_VERSION:+HOCON_JAVA_VERSION="$HOCON_JAVA_VERSION"} ${HOCON_JAVA_JAR:+HOCON_JAVA_JAR="$HOCON_JAVA_JAR"} \
        $vars "$@" "$run_file" 2>/dev/null); then status=0; else status=$?; fi
    [ "$run_file" = "$case_file" ] || rm -rf "$(dirname "$run_file")"
    case "$status" in 126|127)
        echo "the command does not run, exit $status is the shell not finding it or a program it calls. Try it by hand:" >&2
        echo "  $* $case_file" >&2
        exit 2 ;;
    esac
    if [ -f "$RESULTS.timeout" ]; then
        rm -f "$RESULTS.timeout"
        status=timeout
        echo "stopped after $TIMEOUT s: ${case_file#"$DIR"/}" >&2
    fi
    count=$((count + 1))
    [ $((count % 100)) -ne 0 ] || echo "$count cases run" >&2
    printf '%s\037%s\037%s\036' "$case_file" "$status" "$out" >> "$RESULTS"
done

COMMAND="$*" ONLY="$ONLY" TIMEOUT="$TIMEOUT" MODE="$MODE" JAVA_VERSION="$JAVA_VERSION" FORMAT="$FORMAT" RESULTS="$RESULTS" DIR="$DIR" IMPL="$IMPL" VERSION="$VERSION" \
  RAN_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ) python3 - <<'PY'
import hashlib, json, os, pathlib, re, sys

# a lone surrogate has no UTF-8 form; print it as the JSON escape it came in as
safe = lambda text: re.sub(r"[\ud800-\udfff]", lambda m: "\\u{:04x}".format(ord(m.group())), text)

mode, root = os.environ["MODE"], pathlib.Path(os.environ["DIR"])
java_version = os.environ["JAVA_VERSION"]


def at_least(version, since):
    """Whether typesafe/config `version` already has what `since` names. `main`
    is newer than any release and a release never has what only main has."""
    if since == "main" or version == "main":
        return version == "main"
    return [int(x) for x in version.split(".")] >= [int(x) for x in since.split(".")]

def same(got, want):
    """JSON equality without Python's: true is not 1, and a list or an object
    holding one is not the same as one holding the other."""
    if isinstance(got, bool) or isinstance(want, bool):
        return type(got) is type(want) and got == want
    if isinstance(got, dict) and isinstance(want, dict):
        return got.keys() == want.keys() and all(same(got[k], want[k]) for k in got)
    if isinstance(got, list) and isinstance(want, list):
        return len(got) == len(want) and all(map(same, got, want))
    return got == want

records = [r for r in pathlib.Path(os.environ["RESULTS"]).read_text(errors="replace").split("\036") if r]

timed_out = "timed out after {} s".format(os.environ["TIMEOUT"])
sections, failures, verdicts, outputs, passed = {}, [], {}, {}, 0
values, answered, unanswered = 0, 0, None  # cases with a value to print, and those it printed JSON for
for record in records:
    path, status, out = record.split("\037", 2)
    case = pathlib.Path(path)
    meta = json.loads(case.with_suffix(".json").read_text())

    # a row typesafe/config changed after that release: from `java_since` on it
    # does what the spec says, or what `java_since` records instead
    since = meta.get("java_since")
    if mode == "java" and since and at_least(java_version, since["version"]):
        meta = {k: v for k, v in meta.items() if k not in ("java_expect", "java_error")}
        meta.update({k: since[k] for k in ("java_expect", "java_error") if k in since})

    # on a row where the spec and typesafe/config disagree, java mode scores
    # against what typesafe/config does instead. Where the spec allows more
    # than one answer, any of `also_valid` passes too, "rejected" for an error
    also = []
    if mode == "java" and "java_expect" in meta:
        want, rejects = meta["java_expect"], False
    elif mode == "java" and "java_error" in meta:
        want, rejects = None, True
    else:
        want, rejects, also = meta.get("expect"), "error" in meta, meta.get("also_valid", [])

    values += not rejects
    if status == "timeout":
        ok, got = False, timed_out
    elif rejects:
        ok, got = status != "0", ("rejected" if status != "0" else out.strip())
    elif status != "0":
        ok, got = "rejected" in also, "rejected (exit {})".format(status)
    else:
        try:
            got_value = json.loads(out)
            answered += 1
            ok, got = any(same(got_value, w) for w in [want] + also), got_value
        except json.JSONDecodeError:
            ok, got = False, out.strip()[:200]

    # a directory case is <section>/<name>/main.conf
    name = case.parent.parent.name if case.name == "main.conf" else case.parent.name
    rel = str(case.relative_to(root))
    # an open question is not a result: it counts as neither a pass nor a failure,
    # and the headline number must agree with the per-case verdict
    if "review" in meta:
        ok = False
    if not rejects and unanswered is None:
        unanswered = rel
    verdicts[rel] = "open" if "review" in meta else "pass" if ok else "fail"
    # the contested rows are worth keeping verbatim: a report wants to show what
    # each implementation actually did, not only whether it agreed
    if "java" in meta or "review" in meta:
        outputs[rel] = timed_out if status == "timeout" else "rejected" if status != "0" else out.strip()
    tally = sections.setdefault(name, {"total": 0, "passed": 0})
    tally["total"] += 1
    tally["passed"] += ok
    passed += ok
    if not ok:
        failures.append({
            "case": str(case.relative_to(root)),
            "spec": meta.get("spec"),
            "rule": meta.get("why"),
            "expected": "rejected" if rejects else want,
            "got": got,
            **({"open_question": meta["review"]} if "review" in meta else {}),
            **({"java": meta["java"]} if "java" in meta else {}),
        })

# a fingerprint of the cases this run was scored against, so a report that has
# fallen behind the suite can be told from one that has not
digest = hashlib.sha256()
for path in sorted(root.rglob("*.conf")):
    digest.update(path.relative_to(root).as_posix().encode())
    digest.update(path.read_bytes())
    if path.with_suffix(".json").exists():
        digest.update(path.with_suffix(".json").read_bytes())

# the suite's release, from VERSION beside run.sh: "unreleased" between releases,
# where the digest tells one checkout from another
version_file = root.parent / "VERSION"
suite_version = version_file.read_text().strip() if version_file.exists() else "unknown"

total = len(records)
report = {
    "suite": "hocon-conformance",
    "suite_version": suite_version,
    "implementation": os.environ["IMPL"],
    "version": os.environ["VERSION"],
    "mode": mode,
    **({"java_version": java_version} if mode == "java" else {}),
    "command": os.environ["COMMAND"],
    "ran_at": os.environ["RAN_AT"],
    "suite_digest": digest.hexdigest()[:16],
    "total": total,
    "passed": passed,
    "percent": round(100 * passed / total, 1) if total else 0.0,
    "sections": dict(sorted(sections.items())),
    "cases": dict(sorted(verdicts.items())),
    "outputs": dict(sorted(outputs.items())),
    "failures": failures,
}

if os.environ["FORMAT"] == "json":
    sys.stdout.write(safe(json.dumps(report, indent=2, ensure_ascii=False)))
    print()
else:
    bar = lambda p, n: "#" * round(20 * p / n) + "." * (20 - round(20 * p / n)) if n else ""
    print("{} {} — {} mode".format(report["implementation"], report["version"], mode))
    print("{}  {}/{}  {}%\n".format(bar(passed, total), passed, total, report["percent"]))
    for name, t in report["sections"].items():
        if t["passed"] < t["total"]:
            print("  {:<46} {:>3}/{}".format(name, t["passed"], t["total"]))
    # an open question is listed apart: its expected and got may well agree
    failing = [f for f in failures if "open_question" not in f]
    open_questions = [f for f in failures if "open_question" in f]
    for title, rows in (("failing", failing), ("open questions, for a human to settle", open_questions)):
        if rows:
            print("\n{} {}:".format(len(rows), title))
        for f in rows:
            print("\n  {}\n    rule     {}\n    expected {}\n    got      {}".format(
                f["case"], (f["rule"] or f.get("open_question") or "")[:100],
                safe(json.dumps(f["expected"], ensure_ascii=False))[:100],
                safe(json.dumps(f["got"], ensure_ascii=False))[:100]))
    if not failing:
        print("\n  everything this suite can check, checks out")

if values and not answered and not os.environ["ONLY"]:
    sys.stdout.flush()
    sys.exit(print("the command printed JSON for none of the {} cases that have a value: it does not run, or prints something else. "
                   "What passed are inputs it should reject. Try it by hand:\n  {} {}".format(
                       values, os.environ["COMMAND"], root / unanswered), file=sys.stderr) or 2)
sys.exit(0 if not any("open_question" not in f for f in failures) else 1)
PY
