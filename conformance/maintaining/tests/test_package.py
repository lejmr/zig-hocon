"""The conformance package as its users get it: run.sh, the CI gate, the GitHub
Action's two steps and the release tarball. Needs a POSIX shell and python3,
as the suite does.

    python3 -m unittest discover -s conformance/maintaining/tests
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
PACKAGE = HERE.parents[1]  # conformance/
ORACLE = [sys.executable, str(HERE / "oracle.py")]
GATE = [sys.executable, str(PACKAGE / "ci" / "gate.py")]


def run_sh(*args, suite=None):
    """run.sh's exit status and the report it printed."""
    cmd = ["sh", str(PACKAGE / "run.sh")] + (["--dir", str(suite)] if suite else []) + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True)
    report = json.loads(p.stdout) if p.stdout.strip().startswith("{") else None
    return p.returncode, report, p.stderr


def fixture_suite(root):
    """Four cases: one to parse, one to reject, one with two right answers and
    an open question."""
    suite = root / "suite"
    cases = {
        "parse/001-number": ("a = 1\n", {"spec": "HOCON.md#x", "why": "a number", "expect": {"a": 1}}),
        "reject/001-unclosed": ("a = {\n", {"spec": "HOCON.md#x", "why": "an unclosed brace", "error": "Parse"}),
        "either/001-order": ("a = 1\n", {"spec": "HOCON.md#x", "why": "either", "expect": {"a": 2}, "also_valid": [{"a": 1}]}),
        "open/001-question": ("a = 1\n", {"spec": "HOCON.md#x", "why": "unsettled", "expect": {"a": 1}, "review": "who knows"}),
    }
    for name, (conf, meta) in cases.items():
        path = suite / (name + ".conf")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(conf)
        path.with_suffix(".json").write_text(json.dumps(meta))
    (root / "VERSION").write_text("9.9.9\n")
    return suite


def report_of(passed, failed, mode="spec", extra=None):
    """A report as run.sh prints it, for the cases named."""
    cases = {c: "pass" for c in passed}
    cases.update({c: "fail" for c in failed})
    report = {
        "suite": "hocon-conformance", "suite_version": "1.0.0", "implementation": "p", "version": "1",
        "mode": mode, "suite_digest": "0" * 16, "total": len(cases), "passed": len(passed),
        "sections": {"s": {"total": len(cases), "passed": len(passed)}}, "cases": cases, "outputs": {},
        "failures": [{"case": c, "rule": "rule of " + c, "expected": {"a": 1}, "got": "rejected (exit 1)"} for c in failed],
    }
    report.update(extra or {})
    return report


def temp_dir():
    """A new directory by its real path: macOS's /var is a symlink, and the action
    reports where it ended up."""
    return pathlib.Path(tempfile.mkdtemp()).resolve()


class RunSh(unittest.TestCase):
    def setUp(self):
        self.tmp = temp_dir()
        self.addCleanup(shutil.rmtree, self.tmp)

    def script(self, body):
        path = self.tmp / "parser.sh"
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
        return str(path)

    def test_a_parser_that_hangs_is_stopped_and_fails(self):
        # what it started is stopped too, or the run would wait for it; and a
        # hang is no rejection: reject/001 fails
        hang = self.script('case "$1" in *reject*) sleep 60 & wait ;; *) echo \'{"a":1}\' ;; esac')
        started = time.monotonic()
        status, report, err = run_sh("--timeout", "1", "--", hang, suite=fixture_suite(self.tmp))
        self.assertEqual(status, 1)
        self.assertEqual([(f["case"], f["got"]) for f in report["failures"] if "open_question" not in f],
                         [("reject/001-unclosed.conf", "timed out after 1 s")])
        self.assertIn("stopped after 1 s: reject/001-unclosed.conf", err)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(run_sh("--timeout", "soon", "--", "true")[0], 1)

    def test_a_parser_that_does_not_run_has_no_score(self):
        suite = fixture_suite(self.tmp)
        status, report, err = run_sh("--", "./no-such-parser", suite=suite)
        self.assertEqual((status, report), (2, None))
        self.assertIn("the command does not run", err)
        for command in ("false", "true"):
            status, _, err = run_sh("--", command, suite=suite)
            self.assertEqual(status, 2, command)
            self.assertIn("JSON for none of the 3 cases", err)
        # one case a real parser may well reject: that is a score
        self.assertEqual(run_sh("--only", "parse/", "--", "false", suite=suite)[0], 1)

    def test_help_has_every_option(self):
        out = subprocess.run(["sh", str(PACKAGE / "run.sh"), "--help"], capture_output=True, text=True).stdout
        for option in ("--java-version", "--timeout", "--only", "--text", "Exits 0"):
            self.assertIn(option, out)
        self.assertNotIn("set -eu", out)
        out = subprocess.run(GATE + ["--help"], capture_output=True, text=True).stdout
        self.assertIn("fewer than N % of the cases pass", out)

    def test_scores_a_fixture_suite(self):
        status, report, _ = run_sh("--", *ORACLE, suite=fixture_suite(self.tmp))
        self.assertEqual(status, 0)
        self.assertEqual((report["passed"], report["total"]), (3, 4))
        self.assertEqual(report["cases"]["open/001-question.conf"], "open")
        self.assertEqual(report["suite_version"], "9.9.9")
        self.assertEqual(report["version"], "oracle 1.0")

    def test_a_failing_case_exits_1(self):
        status, report, _ = run_sh("--", *ORACLE, "--fail", "parse/", suite=fixture_suite(self.tmp))
        self.assertEqual(status, 1)
        self.assertEqual(report["cases"]["parse/001-number.conf"], "fail")

    def test_the_real_suite_names_its_version(self):
        status, report, _ = run_sh("--only", "size-in-bytes-format", "--", *ORACLE)
        self.assertEqual(status, 0, report and report["failures"])
        self.assertEqual(report["passed"], report["total"])
        self.assertEqual(report["suite_version"], (PACKAGE / "VERSION").read_text().strip())


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = temp_dir()
        self.addCleanup(shutil.rmtree, self.tmp)

    def gate(self, report, *args, baseline=None):
        (self.tmp / "r.json").write_text(json.dumps(report))
        if baseline is not None:
            (self.tmp / "b.json").write_text(json.dumps(baseline))
            args = args + ("--baseline", str(self.tmp / "b.json"))
        summary, outputs = self.tmp / "summary.md", self.tmp / "outputs"
        for f in (summary, outputs):
            f.write_text("")
        p = subprocess.run(GATE + [str(self.tmp / "r.json"), "--summary", str(summary), "--outputs", str(outputs),
                                   "--annotations", "github"] + list(args), capture_output=True, text=True)
        out = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
        return p.returncode, out, summary.read_text(), p.stdout + p.stderr

    def test_without_a_bar_any_failure_fails(self):
        self.assertEqual(self.gate(report_of(["a"], []))[0], 0)
        self.assertEqual(self.gate(report_of(["a"], ["b"]))[0], 1)

    def test_min_percent(self):
        report = report_of(["a", "b", "c"], ["d"])
        self.assertEqual(self.gate(report, "--min-percent", "75")[0], 0)
        status, out, summary, _ = self.gate(report, "--min-percent", "75.1")
        self.assertEqual(status, 1)
        self.assertEqual(out["percent"], "75.0")
        self.assertIn("below the 75.1 % required", summary)

    def test_the_summary_lists_every_failing_case(self):
        failed = ["case-{:03}.conf".format(i) for i in range(120)]
        _, _, summary, _ = self.gate(report_of(["a"], failed), "--min-percent", "0")
        self.assertEqual([c for c in failed if c not in summary], [])
        _, _, summary, _ = self.gate(report_of(["a"], failed), baseline=report_of(["a"] + failed, []))
        self.assertEqual([c for c in failed if summary.count("`{}`".format(c)) != 2], [])

    def test_a_lone_surrogate_in_a_failure_is_written_as_its_escape(self):
        report = report_of(["a"], ["b"])
        report["failures"][0]["got"] = {"a": "\ud83d"}
        status, _, summary, log = self.gate(report, baseline=report_of(["a", "b"], []))
        self.assertEqual(status, 1, log)
        self.assertIn("\\ud83d", summary)
        self.assertIn("::error title=HOCON conformance regression::b", log)

    def test_a_regression_fails_and_is_annotated(self):
        status, out, summary, log = self.gate(report_of(["a"], ["b"]), baseline=report_of(["a", "b"], []))
        self.assertEqual(status, 1)
        self.assertEqual((out["regressions"], out["improvements"]), ("1", "0"))
        self.assertIn("1 regression", summary)
        self.assertIn("::error title=HOCON conformance regression::b: rule of b", log)

    def test_a_case_that_always_failed_or_is_new_is_no_regression(self):
        status, out, summary, _ = self.gate(report_of(["a", "c"], ["b", "new"]), baseline=report_of(["a"], ["b", "c"]))
        self.assertEqual(status, 0)
        self.assertEqual((out["regressions"], out["improvements"], out["failed"]), ("0", "1", "2"))
        self.assertIn("update the baseline", summary)
        self.assertIn("1 case the baseline does not have (0 pass)", summary)

    def test_baseline_and_min_percent_both_apply(self):
        report, baseline = report_of(["a"], ["b"]), report_of(["a"], ["b"])
        self.assertEqual(self.gate(report, "--min-percent", "50", baseline=baseline)[0], 0)
        self.assertEqual(self.gate(report, "--min-percent", "60", baseline=baseline)[0], 1)

    def test_an_open_question_never_fails_the_job(self):
        report = report_of(["a"], ["q"])
        report["failures"][0]["open_question"] = "who knows"
        report["cases"]["q"] = "open"
        self.assertEqual(self.gate(report)[0], 0)

    def test_modes_do_not_mix(self):
        status, _, _, log = self.gate(report_of(["a"], [], mode="java", extra={"java_version": "1.4.9"}), baseline=report_of(["a"], []))
        self.assertEqual(status, 2)
        self.assertIn("compare runs of one mode", log)

    def badge(self, report, *args, spec=None):
        (self.tmp / "r.json").write_text(json.dumps(report))
        if spec is not None:
            (self.tmp / "s.json").write_text(json.dumps(spec))
            args = args + ("--badge-spec", str(self.tmp / "s.json"))
        p = subprocess.run(GATE + [str(self.tmp / "r.json"), "--min-percent", "0", "--badge", str(self.tmp / "b.json")] + list(args),
                           capture_output=True, text=True)
        return json.loads((self.tmp / "b.json").read_text()) if p.returncode == 0 else p

    def test_a_badge_of_one_run(self):
        self.assertEqual(self.badge(report_of(["a"], [])),
                         {"schemaVersion": 1, "label": "HOCON 1.0.0", "message": "100%", "color": "brightgreen"})
        # 9999 of 10000 is not 100 %, however it rounds
        nearly = self.badge(report_of([str(i) for i in range(9999)], ["x"]))
        self.assertEqual((nearly["message"], nearly["color"]), ("99.9%", "green"))
        self.assertEqual(self.badge(report_of(["a", "b", "c"], ["d"]))["color"], "yellow")
        self.assertEqual(self.badge(report_of(["a"], ["b", "c"]))["color"], "red")
        java = self.badge(report_of(["a"], ["b"], mode="java", extra={"java_version": "1.4.9"}), "--badge-label", "my parser")
        self.assertEqual((java["label"], java["message"], java["color"]), ("my parser", "java 50.0%", "orange"))
        main = self.badge(report_of(["a"], [], mode="java", extra={"java_version": "main"}))
        self.assertEqual(main["message"], "java main 100%")

    def test_a_badge_of_java_beside_the_spec(self):
        java, spec = report_of(["a"] * 0 + ["a", "b", "c"], ["d"], mode="java", extra={"java_version": "1.4.9"}), report_of(["a"], [])
        self.assertEqual(self.badge(java, spec=spec),
                         {"schemaVersion": 1, "label": "HOCON 1.0.0", "message": "java 75.0% · spec 100%", "color": "brightgreen"})
        main = dict(java, java_version="main")
        b = self.badge(main, "--badge-label", "HOCON {version} (Zig)", spec=spec)
        self.assertEqual((b["label"], b["message"]), ("HOCON 1.0.0 (Zig)", "java main 75.0% · spec 100%"))
        # between releases the label has no version to name
        b = self.badge(dict(java, suite_version="unreleased"), spec=dict(spec, suite_version="unreleased"))
        self.assertEqual(b["label"], "HOCON")
        refused = self.badge(spec, spec=spec)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("puts a spec run beside a java run", refused.stderr)

    def test_a_badge_previewed_from_its_url(self):
        sys.path.insert(0, str(PACKAGE / "ci"))
        import gate
        url = gate.badge_url({"label": "HOCON 1.0.0 (Zig)", "message": "java main-x_y 84.6% · spec 100%", "color": "brightgreen"})
        self.assertEqual(url, "https://img.shields.io/badge/HOCON%201.0.0%20(Zig)-java%20main--x__y%2084.6%25%20%C2%B7%20spec%20100%25-brightgreen")
        status, _, summary, log = self.gate(report_of(["a"], []), "--badge", str(self.tmp / "b.json"))
        self.assertEqual(status, 0)
        preview = "https://img.shields.io/badge/HOCON%201.0.0-100%25-brightgreen"
        self.assertIn("![HOCON 1.0.0 | 100%]({})".format(preview), summary)
        self.assertIn("badge: {} ({})".format(self.tmp / "b.json", preview), log)

    def test_not_a_report(self):
        (self.tmp / "r.json").write_text("")
        p = subprocess.run(GATE + [str(self.tmp / "r.json")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a conformance report", p.stderr)


def action_steps():
    """The scripts of action.yml's steps, by id. Read without a YAML library,
    which python3 does not ship: each is a `run: |` block."""
    steps, step = {}, None
    lines = (PACKAGE / "action.yml").read_text().splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"\s+- id: (\w+)$", lines[i])
        if m:
            step = m.group(1)
        elif re.match(r"\s+run: \|$", lines[i]):
            indent, block = None, []
            i += 1
            while i < len(lines):
                body = lines[i]
                if body.strip() and indent is None:
                    indent = len(body) - len(body.lstrip())
                if body.strip() and len(body) - len(body.lstrip()) < indent:
                    break
                block.append(body[indent:] if body.strip() else "")
                i += 1
            steps[step] = "\n".join(block) + "\n"
            continue
        i += 1
    return steps


class Action(unittest.TestCase):
    """action.yml's steps as GitHub runs them: `sh -e`, the inputs in the
    environment, GITHUB_OUTPUT and GITHUB_STEP_SUMMARY files."""

    def setUp(self):
        self.tmp = temp_dir()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.steps = action_steps()
        self.adapter = self.tmp / "my adapter.sh"
        self.adapter.write_text('#!/bin/sh\nexec "{}" "{}" "$@"\n'.format(*ORACLE))
        self.adapter.chmod(0o755)

    def step(self, name, env):
        output, summary = self.tmp / (name + ".out"), self.tmp / "summary.md"
        output.write_text("")
        summary.touch()
        full = dict(os.environ, SUITE=str(PACKAGE), RUNNER_TEMP=str(self.tmp), GITHUB_OUTPUT=str(output),
                    GITHUB_STEP_SUMMARY=str(summary), **env)
        p = subprocess.run(["sh", "-e", "-c", self.steps[name]], cwd=self.tmp, env=full, capture_output=True, text=True)
        return p.returncode, dict(l.split("=", 1) for l in output.read_text().splitlines()), p.stdout + p.stderr

    def action(self, command, **inputs):
        env = {"COMMAND": command, "MODE": "spec", "JAVA_VERSION": "", "ONLY": "size-in-bytes-format", "IMPL": "", "VERSION": "", "REPORT": ""}
        env.update({k.upper(): v for k, v in inputs.items()})
        status, run_out, log = self.step("run", env)
        if status:
            return status, run_out, log
        status, gate_out, log = self.step("gate", {"REPORT": run_out["report"], "JAVA_REPORT": run_out.get("java-report", ""), "BASELINE": env.get("BASELINE", ""),
                                                   "MIN_PERCENT": env.get("MIN_PERCENT", ""), "BADGE": env.get("BADGE", ""),
                                                   "BADGE_LABEL": env.get("BADGE_LABEL", ""), "BADGE_SPEC": env.get("BADGE_SPEC", "")})
        return status, dict(run_out, **gate_out), log

    def test_has_the_two_steps(self):
        self.assertEqual(sorted(self.steps), ["gate", "run"])

    def test_a_passing_parser(self):
        status, out, log = self.action("'./my adapter.sh'", impl="mine", version="2.0")
        self.assertEqual(status, 0, log)
        self.assertEqual(out["percent"], "100.0")
        self.assertEqual(out["suite-version"], (PACKAGE / "VERSION").read_text().strip())
        report = json.loads(pathlib.Path(out["report"]).read_text())
        self.assertEqual((report["implementation"], report["version"], report["mode"]), ("mine", "2.0", "spec"))
        self.assertIn("HOCON conformance: mine (2.0), spec mode", (self.tmp / "summary.md").read_text())
        self.assertEqual(out["badge"], out["report"][:-len(".json")] + ".badge.json")
        self.assertEqual(json.loads(pathlib.Path(out["badge"]).read_text())["message"], "100%")

    def test_a_badge_where_it_is_asked_for(self):
        status, out, log = self.action("false", min_percent="0", badge="badges/hocon.spec.json", badge_label="mine")
        self.assertEqual(status, 0, log)
        self.assertEqual(out["badge"], str(self.tmp / "badges" / "hocon.spec.json"))
        self.assertEqual(json.loads(pathlib.Path(out["badge"]).read_text()),
                         {"schemaVersion": 1, "label": "mine", "message": "0.0%", "color": "red"})

    def test_both_modes_in_one_step(self):
        status, out, log = self.action("'./my adapter.sh'", mode="both", badge="badges/hocon.json")
        self.assertEqual(status, 0, log)
        spec, java = (json.loads(pathlib.Path(out[k]).read_text()) for k in ("report", "java-report"))
        self.assertEqual((spec["mode"], java["mode"]), ("spec", "java"))
        self.assertEqual([pathlib.Path(out[k]).name for k in ("report", "java-report")],
                         ["hocon-conformance.json", "hocon-conformance.java.json"])
        self.assertEqual((out["percent"], out["java-percent"], out["java-total"]), ("100.0", "100.0", out["total"]))
        self.assertEqual(json.loads(pathlib.Path(out["badge"]).read_text())["message"], "java 100% · spec 100%")
        self.assertEqual(out["spec-badge"], str(self.tmp / "badges" / "hocon.spec.json"))
        self.assertEqual(json.loads(pathlib.Path(out["spec-badge"]).read_text())["message"], "100%")
        summary = (self.tmp / "summary.md").read_text()
        self.assertIn("spec mode", summary)
        self.assertIn("java 1.4.9 mode", summary)

    def test_both_modes_gate_the_spec_alone(self):
        # every case fails: the spec run fails the job, the java run is only measured
        status, out, log = self.action("false", mode="both")
        self.assertEqual(status, 1, log)
        self.assertEqual((out["percent"], out["java-percent"]), ("0.0", "0.0"))
        self.assertTrue(pathlib.Path(out["badge"]).exists())
        status, out, log = self.action("false", mode="both", min_percent="0")
        self.assertEqual(status, 0, log)
        status, _, log = self.action("'./my adapter.sh'", mode="both", badge_spec="x.json")
        self.assertEqual(status, 2)
        self.assertIn("badge-spec is for mode java", log)

    def test_a_badge_of_java_beside_the_spec_run(self):
        status, spec, log = self.action("'./my adapter.sh'")
        self.assertEqual(status, 0, log)
        status, out, log = self.action("'./my adapter.sh'", mode="java", min_percent="0", badge="badges/hocon.json",
                                       badge_spec=spec["report"])
        self.assertEqual(status, 0, log)
        b = json.loads(pathlib.Path(out["badge"]).read_text())
        self.assertEqual(b["message"], "java 100% · spec 100%")

    def test_a_regression_against_a_baseline_fails(self):
        status, out, log = self.action("'./my adapter.sh'", report="out/base.json")
        self.assertEqual(status, 0, log)
        self.assertEqual(out["report"], str(self.tmp / "out" / "base.json"))
        status, out, log = self.action("'./my adapter.sh' --fail 001", baseline="out/base.json")
        self.assertEqual(status, 1, log)
        self.assertEqual(out["regressions"], "1")

    def test_a_parser_that_rejects_everything(self):
        status, out, _ = self.action("false", min_percent="0")
        self.assertEqual(status, 0)
        self.assertEqual(out["passed"], "0")
        self.assertEqual(self.action("false")[0], 1)

    def test_java_mode(self):
        status, out, log = self.action("'./my adapter.sh'", mode="java", java_version="main", min_percent="0")
        self.assertEqual(status, 0, log)
        report = json.loads(pathlib.Path(out["report"]).read_text())
        self.assertEqual((report["mode"], report["java_version"]), ("java", "main"))

    def test_a_bad_mode(self):
        status, _, log = self.action("false", mode="lenient")
        self.assertEqual(status, 2)
        self.assertIn("mode must be spec, java or both", log)


class GithubInit(unittest.TestCase):
    """ci/github-init.py: an adapter to edit first, then the workflow and a
    measured baseline, on @conformance-latest or a given release."""

    def setUp(self):
        self.tmp = temp_dir()
        self.addCleanup(shutil.rmtree, self.tmp)

    def init(self, *args):
        return subprocess.run([sys.executable, str(PACKAGE / "ci" / "github-init.py"), "--into", str(self.tmp)] + list(args),
                              capture_output=True, text=True)

    def test_an_adapter_first(self):
        self.assertEqual(self.init().returncode, 0)
        adapter = self.tmp / "ci" / "hocon-adapter.sh"
        self.assertEqual(adapter.read_text(), (PACKAGE / "adapters" / "example.sh").read_text())
        self.assertTrue(os.access(adapter, os.X_OK))
        self.assertFalse((self.tmp / ".github").exists())

    def test_the_workflow_and_its_baseline(self):
        shutil.copy(HERE / "oracle.py", self.tmp / "parse.py")
        p = self.init("--build", "make all", "--only", "size-in-bytes-format", "--", "python3", "parse.py")
        self.assertEqual(p.returncode, 0, p.stderr)
        flow = (self.tmp / ".github" / "workflows" / "hocon-conformance.yml").read_text()
        self.assertEqual(flow.count("uses: lejmr/zig-hocon/conformance@conformance-latest"), 1)
        self.assertIn("mode: both", flow)
        self.assertIn('      - run: "make all"', flow)
        self.assertEqual(flow.count('command: "python3 parse.py"'), 1)
        self.assertIn("baseline: ci/hocon-conformance.spec.json", flow)
        baseline = json.loads((self.tmp / "ci" / "hocon-conformance.spec.json").read_text())
        self.assertEqual((baseline["mode"], baseline["passed"]), ("spec", baseline["total"]))
        # nothing is replaced without --force
        (self.tmp / "ci" / "hocon-conformance.spec.json").write_text("mine")
        self.assertEqual(self.init("--version", "1.2.3", "--", "x").returncode, 0)
        self.assertEqual((self.tmp / "ci" / "hocon-conformance.spec.json").read_text(), "mine")
        self.assertIn("@conformance-latest", (self.tmp / ".github" / "workflows" / "hocon-conformance.yml").read_text())

    def test_a_given_release(self):
        shutil.copy(HERE / "oracle.py", self.tmp / "parse.py")
        p = self.init("--version", "1.2.3", "--only", "size-in-bytes-format", "--", "python3", "parse.py")
        self.assertEqual(p.returncode, 0, p.stderr)
        flow = (self.tmp / ".github" / "workflows" / "hocon-conformance.yml").read_text()
        self.assertEqual(flow.count("uses: lejmr/zig-hocon/conformance@conformance-v1.2.3"), 1)
        self.assertNotIn("run:", flow)
        self.assertEqual(self.init("--version", "1.2", "--", "x").returncode, 2)


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = temp_dir()
        self.addCleanup(shutil.rmtree, self.tmp)

    def release(self, *args):
        return subprocess.run(["sh", str(PACKAGE / "maintaining" / "release.sh")] + list(args), capture_output=True, text=True)

    def test_refuses_what_is_not_a_version(self):
        p = self.release("--check", "1.0")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not a version", p.stderr)

    def test_the_tarball_runs_on_its_own(self):
        p = self.release("--dist", "1.2.3", str(self.tmp / "dist"))
        self.assertEqual(p.returncode, 0, p.stderr)
        tarball = self.tmp / "dist" / "hocon-conformance-1.2.3.tar.gz"
        checksum = (self.tmp / "dist" / "hocon-conformance-1.2.3.tar.gz.sha256").read_text().split()
        self.assertEqual(checksum[1], tarball.name)
        with tarfile.open(tarball) as t:
            names = set(t.getnames())
            t.extractall(self.tmp / "x")
        root = "hocon-conformance-1.2.3/"
        for name in ("run.sh", "VERSION", "LICENSE", "README.md", "CHANGELOG.md", "adapters/example.sh",
                     "ci/gate.py", "ci/github-init.py", "maintaining/suite.py", "maintaining/PROCESS.md"):
            self.assertIn(root + name, names)
        self.assertFalse([n for n in names if "/reports/" in n or "/badges/" in n or n.endswith("report.html")
                          or "oracle.sh" in n or "/tests/" in n])
        self.assertEqual(len([n for n in names if n.startswith(root + "suite/") and n.endswith(".json")]),
                         len(list((PACKAGE / "suite").rglob("*.json"))))
        unpacked = self.tmp / "x" / "hocon-conformance-1.2.3"
        p = subprocess.run(["sh", str(unpacked / "run.sh"), "--only", "include-locating", "--"] + ORACLE, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout[-2000:] + p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["suite_version"], "1.2.3")
        self.assertEqual(report["passed"], report["total"])


if __name__ == "__main__":
    unittest.main()
