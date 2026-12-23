"""Decide whether a conformance run passes a CI job, and say why.

    python3 conformance/ci/gate.py REPORT [--baseline FILE] [--min-percent N]
                                   [--summary FILE] [--outputs FILE] [--annotations github]

REPORT is what `run.sh` printed. The run fails the job when:

  --baseline FILE   a case that passes in FILE, an earlier report of the same
                    mode, fails now. New cases and cases that started to pass
                    never fail a job; they are listed, so the baseline can be
                    brought up to date.
  --min-percent N   fewer than N % of the cases pass.
  neither           any case fails, as `run.sh` itself has it.

Both given, both apply. A case marked as an open question in the suite is
neither a pass nor a failure and never fails a job.

--summary appends a Markdown report to FILE (a job summary), --outputs appends
`name=value` lines (passed, total, percent, failed, regressions, improvements, suite-version)
to FILE, each name after --outputs-prefix, and --annotations github prints a workflow command for each regression.
--badge writes FILE as a shields.io endpoint badge: `HOCON 1.0.0 | 97.3%`,
its label --badge-label, in which `{version}` is the suite's release. For a java
run, --badge-spec SPEC puts the spec run SPEC beside it:
`HOCON 1.0.0 | java 84.6% · spec 97.3%`. --badge-format nums has the cases in
place of the share: `HOCON 1.0.0 | 573/589`. Served from a URL, it is a badge in a README:
https://img.shields.io/endpoint?url=<the URL of FILE>
The same badge, drawn from its URL alone, is printed and shown in --summary:
open it to see what the published one will look like.
Exit 0 when the job passes, 1 when it does not, 2 when the input is unusable.

Needs python3 (3.8 or later) and nothing else: the same gate serves any CI.
"""

import argparse
import json
import sys
import urllib.parse

MAX_LISTED = 50


def die(message):
    print("gate: " + message, file=sys.stderr)
    sys.exit(2)


def load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError) as e:
        die("{} {} is not a conformance report: {}".format(what, path, e))
    if not isinstance(report, dict) or report.get("suite") != "hocon-conformance" or "cases" not in report:
        die("{} {} is not a conformance report (expected the JSON run.sh prints)".format(what, path))
    return report


def mode_of(report):
    return report["mode"] + (" " + report["java_version"] if report.get("java_version") else "")


def compare(report, baseline):
    """Cases that passed in the baseline and fail now, the ones that fail there
    and pass now, and the ones the baseline does not have."""
    now, then = report["cases"], baseline["cases"]
    regressions = sorted(c for c, v in now.items() if v == "fail" and then.get(c) == "pass")
    improvements = sorted(c for c, v in now.items() if v == "pass" and then.get(c) == "fail")
    new = sorted(c for c in now if c not in then)
    return regressions, improvements, new


def percent(passed, total):
    return 100.0 * passed / total if total else 0.0


def verdict(report, baseline=None, min_percent=None):
    """Whether the job passes, and the reasons it does not."""
    reasons = []
    failing = [f for f in report["failures"] if "open_question" not in f]
    if baseline is not None:
        regressions = compare(report, baseline)[0]
        if regressions:
            reasons.append("{} case{} that passed in the baseline fail{} now".format(
                len(regressions), "" if len(regressions) == 1 else "s", "s" if len(regressions) == 1 else ""))
    if min_percent is not None:
        score = percent(report["passed"], report["total"])
        if score < min_percent:
            reasons.append("{:.1f} % pass, below the {:g} % required".format(score, min_percent))
    if baseline is None and min_percent is None and failing:
        reasons.append("{} case{} fail{}".format(len(failing), "" if len(failing) == 1 else "s", "s" if len(failing) == 1 else ""))
    return not reasons, reasons


def short(value, limit=120):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def code(text):
    """Inline code that survives backticks inside it."""
    text = str(text)
    fence = "``" if "`" in text else "`"
    return "{0} {1} {0}".format(fence, text) if fence == "``" else "`{}`".format(text)


def markdown(report, ok, reasons, baseline=None, min_percent=None, preview=None):
    out = []
    title = "HOCON conformance: {} ({}), {} mode".format(report["implementation"], report["version"], mode_of(report))
    out.append("### {} {}".format("✅" if ok else "❌", title))
    out.append("")
    if preview is not None:
        b = preview
        out.append("![{} | {}]({})".format(b["label"], b["message"], badge_url(b)))
        out.append("")
    out.append("**{:.1f} %** — {} of {} cases pass. Suite {}, cases {}.".format(
        percent(report["passed"], report["total"]), report["passed"], report["total"],
        report.get("suite_version", "unknown"), code(report.get("suite_digest", "?"))))
    out.append("")
    if reasons:
        out.append("Fails the job: " + "; ".join(reasons) + ".")
        out.append("")
    elif baseline is not None or min_percent is not None:
        bars = []
        if baseline is not None:
            bars.append("nothing that passed in the baseline fails")
        if min_percent is not None:
            bars.append("at least {:g} % pass".format(min_percent))
        out.append("Passes: " + " and ".join(bars) + ".")
        out.append("")

    failures = {f["case"]: f for f in report["failures"]}
    if baseline is not None:
        regressions, improvements, new = compare(report, baseline)
        if regressions:
            out.append("#### {} regression{}".format(len(regressions), "" if len(regressions) == 1 else "s"))
            out.append("")
            for case in regressions[:MAX_LISTED]:
                f = failures.get(case, {})
                out.append("- {} — {}  ".format(code(case), f.get("rule") or ""))
                out.append("  expected {}, got {}".format(code(short(f.get("expected"))), code(short(f.get("got")))))
            if len(regressions) > MAX_LISTED:
                out.append("- … and {} more, in the report".format(len(regressions) - MAX_LISTED))
            out.append("")
        if improvements:
            out.append("{} case{} that fail{} in the baseline pass{} now: update the baseline to keep {}.".format(
                len(improvements), "" if len(improvements) == 1 else "s", "s" if len(improvements) == 1 else "",
                "es" if len(improvements) == 1 else "", "it" if len(improvements) == 1 else "them"))
            out.append("")
        if new:
            new_passing = sum(1 for c in new if report["cases"][c] == "pass")
            out.append("{} case{} the baseline does not have ({} pass{}).".format(
                len(new), "" if len(new) == 1 else "s", new_passing, "es" if new_passing == 1 else ""))
            out.append("")

    sections = [(name, t) for name, t in report["sections"].items() if t["passed"] < t["total"]]
    if sections:
        out.append("<details><summary>{} section{} below 100 %</summary>".format(len(sections), "" if len(sections) == 1 else "s"))
        out.append("")
        out.append("| section | passed |")
        out.append("|---|---|")
        for name, t in sections:
            out.append("| {} | {}/{} |".format(name, t["passed"], t["total"]))
        out.append("")
        out.append("</details>")
        out.append("")

    failing = [f for f in report["failures"] if "open_question" not in f]
    if failing:
        out.append("<details><summary>{} failing case{}</summary>".format(len(failing), "" if len(failing) == 1 else "s"))
        out.append("")
        for f in failing[:MAX_LISTED]:
            out.append("- {} — {}  ".format(code(f["case"]), f.get("rule") or ""))
            out.append("  expected {}, got {}".format(code(short(f.get("expected"))), code(short(f.get("got")))))
        if len(failing) > MAX_LISTED:
            out.append("- … and {} more, in the report".format(len(failing) - MAX_LISTED))
        out.append("")
        out.append("</details>")
        out.append("")
    return "\n".join(out) + "\n"


def score_text(report):
    """97.3, or 100 only when every case passed: 9999 of 10000 is 99.9."""
    if report["total"] and report["passed"] == report["total"]:
        return "100"
    return "{:.1f}".format(min(percent(report["passed"], report["total"]), 99.9))


def badge(report, label=None, spec=None, form="percentage"):
    """A shields.io endpoint badge of the score, the suite's release in the label.

    A spec run: `HOCON 1.0.0 | 97.3%`, the spec being what the score means. A
    java run: `HOCON 1.0.0 | java 84.6%`.
    A java run with the spec run beside it (`spec`): `HOCON 1.0.0 | java 84.6% ·
    spec 97.3%`. A lightbend/config other than the release --java scores
    against by default is named: `java main 85.1%`, one badge per release, so a
    URL picks it. `{version}` in `label` is the suite's release, left out
    between releases; the colour is the spec's score where there is one. With
    `form` "nums" the cases stand in place of the share: `java 498/589`."""
    if spec is not None and (report["mode"] != "java" or spec["mode"] != "spec"):
        raise ValueError("a badge of two runs is a java run with a spec run beside it")

    def score(run):
        return "{}/{}".format(run["passed"], run["total"]) if form == "nums" else score_text(run) + "%"

    def part(run):
        java = run.get("java_version", "1.4.9")
        name = "java" + ("" if java == "1.4.9" else " " + java) if run["mode"] == "java" else "spec"
        return "{} {}".format(name, score(run))

    version = report.get("suite_version", "")
    label = "HOCON {version}" if label is None else label
    label = label.replace("{version}", "" if version in ("", "unreleased", "unknown") else version)
    scored = spec if spec is not None else report
    share = percent(scored["passed"], scored["total"])
    colours = ((100, "brightgreen"), (95, "green"), (85, "yellowgreen"), (70, "yellow"), (50, "orange"), (0, "red"))
    return {
        "schemaVersion": 1,
        "label": " ".join(label.split()),
        "message": (score(report) if report["mode"] == "spec" else part(report))
                   + ("" if spec is None else " · " + part(spec)),
        "color": next(c for floor, c in colours if share >= floor),
    }


def badge_url(b):
    """The badge drawn by shields.io from its URL alone, the way an endpoint
    file is drawn: a preview of the published one, nothing to host."""
    part = lambda text: urllib.parse.quote(text.replace("-", "--").replace("_", "__"), safe="()")
    return "https://img.shields.io/badge/{}-{}-{}".format(part(b["label"]), part(b["message"]), b["color"])


def escape_annotation(text):
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("report")
    p.add_argument("--baseline")
    p.add_argument("--min-percent", type=float)
    p.add_argument("--summary")
    p.add_argument("--outputs")
    p.add_argument("--outputs-prefix", default="")
    p.add_argument("--annotations", choices=["github"])
    p.add_argument("--badge")
    p.add_argument("--badge-label")
    p.add_argument("--badge-spec")
    p.add_argument("--badge-format", choices=["percentage", "nums"], default="percentage")
    args = p.parse_args(argv)

    report = load(args.report, "report")
    baseline = load(args.baseline, "baseline") if args.baseline else None
    if baseline is not None and mode_of(baseline) != mode_of(report):
        die("the baseline is a {} run and the report a {} run: compare runs of one mode".format(
            mode_of(baseline), mode_of(report)))
    if args.min_percent is not None and not 0 <= args.min_percent <= 100:
        die("--min-percent must be between 0 and 100")

    spec = load(args.badge_spec, "spec report") if args.badge_spec else None
    if spec is not None and (report["mode"] != "java" or spec["mode"] != "spec"):
        die("--badge-spec puts a spec run beside a java run: this run is {}, {} is {}".format(
            mode_of(report), args.badge_spec, mode_of(spec)))
    the_badge = badge(report, args.badge_label, spec, args.badge_format) if args.badge else None

    ok, reasons = verdict(report, baseline, args.min_percent)
    regressions, improvements, _ = compare(report, baseline) if baseline is not None else ([], [], [])

    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(markdown(report, ok, reasons, baseline, args.min_percent, the_badge))
    if args.outputs:
        failed = sum(1 for f in report["failures"] if "open_question" not in f)
        with open(args.outputs, "a", encoding="utf-8") as f:
            for name, value in (("passed", report["passed"]), ("total", report["total"]),
                                ("percent", "{:.1f}".format(percent(report["passed"], report["total"]))),
                                ("failed", failed), ("regressions", len(regressions)),
                                ("improvements", len(improvements)),
                                ("suite-version", report.get("suite_version", "unknown"))):
                f.write("{}{}={}\n".format(args.outputs_prefix, name, value))
    if args.badge:
        with open(args.badge, "w", encoding="utf-8") as f:
            json.dump(the_badge, f)
            f.write("\n")
    if args.annotations == "github":
        failures = {f["case"]: f for f in report["failures"]}
        # GitHub shows ten error annotations a step; the summary has the rest
        for case in regressions[:10]:
            f = failures.get(case, {})
            print("::error title=HOCON conformance regression::{}".format(escape_annotation(
                "{}: {} (expected {}, got {})".format(case, f.get("rule") or "", short(f.get("expected")), short(f.get("got"))))))

    print("{} ({}), {} mode: {}/{} ({:.1f} %){}".format(
        report["implementation"], report["version"], mode_of(report), report["passed"], report["total"],
        percent(report["passed"], report["total"]),
        "" if baseline is None else ", {} regression{}, {} improvement{}".format(
            len(regressions), "" if len(regressions) == 1 else "s", len(improvements), "" if len(improvements) == 1 else "s")))
    for reason in reasons:
        print("fails: " + reason)
    if args.badge:
        print("badge: {} ({})".format(args.badge, badge_url(the_badge)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
