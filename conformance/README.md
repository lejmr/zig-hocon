# HOCON conformance suite

Every case here is one sentence of the [HOCON specification](https://github.com/lejmr/zig-hocon/blob/main/spec/HOCON.md), written as a config file and the value it must produce. The suite is data, not code: a runner in any language is a directory walk and a JSON compare.

## What is in here

```
suite/        the cases — one directory per heading of the specification
run.sh        point your parser at the suite, get a result out
adapters/     ten-line shims; example.sh is the one to copy
action.yml    the GitHub Action: the suite as a step of your CI
ci/           gate.py, the pass-or-fail of a CI job, for any CI
reports/      results we publish, one file per implementation and mode
maintaining/  how the suite is built and kept honest — you can ignore this
VERSION       the release this is; CHANGELOG.md says what each one changed
```

The suite is released on its own, apart from zig-hocon: a release is a tag `conformance-vX.Y.Z`, followed by `conformance-vX` and `conformance-latest`, and [a GitHub release](https://github.com/lejmr/zig-hocon/releases) with `hocon-conformance-X.Y.Z.tar.gz`, which holds everything above but `reports/`.

## Check your implementation

In your parser's repository, with this one checked out beside it:

```sh
git clone --depth 1 https://github.com/lejmr/zig-hocon ../zig-hocon
mkdir -p ci && cp ../zig-hocon/conformance/adapters/example.sh ci/hocon-adapter.sh   # ~10 lines, edit one of them
../zig-hocon/conformance/run.sh --text -- ./ci/hocon-adapter.sh                      # read the result
../zig-hocon/conformance/run.sh -- ./ci/hocon-adapter.sh > result.json               # or keep it
```

The same adapter goes into your CI, [below](#run-it-in-ci), so do this first: what works here works there.

Needs a POSIX shell and python3. Nothing else, and nothing from outside this directory — the suite travels on its own.

Your adapter is called with one argument, the path to a `.conf` file. It prints the parsed config as compact JSON and exits 0, or exits non-zero to reject the input. Substitutions must be resolved; key order and JSON whitespace do not matter; stderr is yours.

- **How long it takes.** The adapter is started once for each of the 589 cases, so a run is 589 times what your parser takes to start: seconds for a binary, two minutes for a Python package. A line on stderr counts every hundred.
- **A parser that hangs.** A case not finished in 30 seconds is stopped, named on stderr, and fails, also where the input should be rejected. `--timeout 60` gives it a minute.
- **An adapter that does not run.** When the command is not found, or a run of the whole suite gets JSON out of it for no case at all, `run.sh` says so and exits 2. That is no score: a parser that rejects everything would "pass" the 135 cases that must be rejected.
- **The environment.** The adapter gets `PATH`, `HOME` and what the case sets, nothing else, so your shell cannot change a score. What it needs beyond that, a `PYTHONPATH` say, it sets itself.

### Two bars, one suite

```sh
../zig-hocon/conformance/run.sh --spec -- ./ci/hocon-adapter.sh   # default: what HOCON requires
../zig-hocon/conformance/run.sh --java -- ./ci/hocon-adapter.sh   # what lightbend/config 1.4.9 does
../zig-hocon/conformance/run.sh --java-version main -- ./ci/hocon-adapter.sh   # what its unreleased main does
HOCON_JAVA_JAR=config.jar ../zig-hocon/conformance/run.sh --java-version main -- ../zig-hocon/conformance/adapters/oracle.sh hocon-java   # a lightbend/config build of your own
```

They ask the same question on every row but the 89 that carry a `java` kind — the ones where the specification and the reference implementation genuinely part ways. Aim at `--spec` if you want to be correct, at `--java` if you need configs that parse in the JVM world today to keep parsing. To see both, run both: `run.sh` scores one bar at a time, and the GitHub Action does the two in one step. `maintaining/PROCESS.md` explains the difference; the rows where it matters carry `java` in their sidecar.

`--only <text>` narrows a run to matching paths, which is how you work through one section at a time.

## Run it in CI

### GitHub Actions

For another parser's repository, the fewest files that do it: `ci/github-init.py` writes them, with this one checked out beside it as above.

```sh
python3 ../zig-hocon/conformance/ci/github-init.py                                       # ci/hocon-adapter.sh, to edit; skip it if you have one
python3 ../zig-hocon/conformance/ci/github-init.py --build "make" -- ./ci/hocon-adapter.sh
```

`--build` is the command that builds or installs your parser in CI. The second line writes `.github/workflows/hocon-conformance.yml`, one step that scores the parser against the spec and against lightbend/config (`mode: both`), and measures `ci/hocon-conformance.spec.json`, the baseline: the job fails only on a case that passed there and fails now, and its summary shows both scores. It runs on `@conformance-latest`; `--version 0.10.0` names a release instead. A file that is there already stays, unless `--force`.

Written by hand, with more of the inputs:

```yaml
name: HOCON conformance
on: [push, pull_request]

jobs:
  conformance:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: make                      # build your parser
      - uses: lejmr/zig-hocon/conformance@conformance-latest
        with:
          command: ./ci/hocon-adapter.sh
          mode: both                   # or spec, the default, or java
          baseline: ci/hocon-conformance.spec.json
```

The step runs the suite on your adapter, puts the score, the sections below 100 % and the failing cases in the job summary, and fails the job:

- with `baseline`, a report you committed: when a case that passes there fails now. A case that fails there and passes now, or that the baseline does not have, does not fail the job; the summary lists them, so you know to bring the baseline up to date.
- with `min-percent`: when fewer cases pass than that.
- with neither: when any case fails. Use this once your parser passes all of them.

`mode` picks the bar, one of the [two above](#two-bars-one-suite) or both in one step:

| `mode` | runs | fails the job on |
|---|---|---|
| `spec` (default) | against what HOCON requires | the spec run |
| `java` | against what lightbend/config does | the java run |
| `both` | the two, one after the other | the spec run only; the java run is measured, and never fails the job |

With `both`, `baseline` is a spec report and `min-percent` counts for the spec run. To gate both, use two steps, `mode: spec` and `mode: java`, each with its own baseline. The job summary has both scores, the badge shows them side by side, and the java run has outputs of its own, `java-percent` and the others below.

A case the suite marks as an open question never fails a job.

**A baseline** is a report of `run.sh`, committed. `ci/github-init.py` measures the one against the spec; `mode: java` needs one of its own:

```sh
../zig-hocon/conformance/run.sh --spec -- ./ci/hocon-adapter.sh > ci/hocon-conformance.spec.json
../zig-hocon/conformance/run.sh --java -- ./ci/hocon-adapter.sh > ci/hocon-conformance.java.json
```

Measure it with the same dependencies your CI installs: an optional package that is on your machine only is a regression there. If in doubt, take it from CI, a run with `min-percent: 0` whose `outputs.report` you download and commit:

```yaml
      - uses: lejmr/zig-hocon/conformance@conformance-latest
        id: hocon
        with:
          command: ./ci/hocon-adapter.sh
          min-percent: 0
      - uses: actions/upload-artifact@v7
        with:
          name: hocon-conformance
          path: ${{ steps.hocon.outputs.report }}
```

| input | |
|---|---|
| `command` | your adapter, split into words as a shell would; required |
| `mode` | `spec` (default), `java` or `both`, as above |
| `java-version` | with `java` or `both`: the lightbend/config release, e.g. `1.4.9`, or `main` |
| `only` | the cases whose path contains this text |
| `implementation`, `version` | what the report calls your parser; by default the last word of `command` and what `command --version` prints |
| `baseline` | an earlier report of the same mode, with `both` a spec one; a case that passed there and fails now fails the job |
| `min-percent` | the share of cases that must pass |
| `working-directory` | where `command`, `baseline` and `report` are taken from; default `.` |
| `report` | where the JSON report goes; by default the runner's temp directory. With `both` this is the spec run's, and the java run's goes beside it: `result.json` and `result.java.json` |
| `badge` | where the badge goes; by default beside the report. With `both` it carries both scores, and one of the spec alone goes beside it: `hocon.json` and `hocon.spec.json` |
| `badge-label` | the badge's left half; `{version}` is the suite's release; default `HOCON {version}` |
| `badge-spec` | with `java`: a spec run's `report`, shown beside this one in the badge |

Outputs: `passed`, `total`, `percent`, `failed`, `regressions`, `improvements`, `report`, the report's absolute path, `badge`, the score as a badge (below), and `suite-version`, the release that ran. With `both` these are the spec run's, and there are `java-passed`, `java-total`, `java-percent`, `java-failed`, `java-report`, and `spec-badge`, the badge of the spec alone. The step only measures: it writes the report and the badge on the runner and commits, pushes or publishes nothing; what happens to them is up to the steps after it. The step needs `sh` and `python3`, which the Linux and macOS runners have; in a `container:` job the image needs them too. Windows runners are not supported.

#### Which release

The ref after `@` picks the suite, pinned or not:

| ref | runs |
|---|---|
| `@conformance-v0.10.0` | that release: the same cases on every run, so a baseline stays comparable |
| `@conformance-v0` | the newest 0.x; from 1.0 on, `@conformance-v1` is the newest 1.x: new cases as they are released, nothing that changes what a case expects; before 1.0 a 0.x release may change that too ([Versions](#versions)) |
| `@conformance-latest` | the newest release, a new major one included |
| `@<commit>` | the strictest pin: a tag can be moved, a commit cannot |

`suite-version` and the report's `suite_version` say which release a floating ref stood for. A `baseline` works with any of them, whichever release measured it: a case it does not have never fails the job. The one thing `@conformance-latest` can bring is a release that changes what a case expects ([Versions](#versions)), and a job that goes red without a change of yours; measure the baseline again then, or pin a release and choose when.

### Any other CI

The tarball of a release holds the same runner and gate. Pinned:

```sh
curl -fsSL https://github.com/lejmr/zig-hocon/releases/download/conformance-v0.10.0/hocon-conformance-0.10.0.tar.gz | tar xz
sh hocon-conformance-0.10.0/run.sh -- ./ci/hocon-adapter.sh > result.json || [ $? -eq 1 ]
python3 hocon-conformance-0.10.0/ci/gate.py result.json --baseline ci/hocon-conformance.spec.json
```

The newest release, from the repository at the tag `conformance-latest` (or `conformance-v0`):

```sh
mkdir hocon && curl -fsSL https://github.com/lejmr/zig-hocon/archive/refs/tags/conformance-latest.tar.gz | tar xz -C hocon --strip-components=1
sh hocon/conformance/run.sh -- ./ci/hocon-adapter.sh > result.json || [ $? -eq 1 ]
python3 hocon/conformance/ci/gate.py result.json --min-percent 90
```

`gate.py` exits 1 when the job should fail and 0 when not, takes `--baseline` and `--min-percent` as the action does, and writes a Markdown summary with `--summary <file>`. `python3 ci/gate.py --help` has the rest.

## Badges

The action writes the score as a [shields.io](https://shields.io) badge, a small JSON file and a URL that names it. `mode: both` shows both scores, lightbend/config first:

| badge | from |
|---|---|
| `HOCON 0.10.0 \| java 84.6% · spec 97.3%` | `mode: both` |
| `HOCON 0.10.0 \| java main 85.1% · spec 97.3%` | the same with `java-version: main` |
| `HOCON 0.10.0 \| 97.3%` | `mode: spec`, and `mode: both` beside the first: the spec is what the score means |
| `HOCON 0.10.0 \| java 84.6%` | `mode: java` |

One file per badge, so the URL picks it. A second lightbend/config needs no second spec run: a step with `mode: java`, its `java-version`, and `badge-spec` set to the first step's `report` output puts the spec score it already has beside it. Every run's job summary shows its badge, drawn by shields.io from a URL of its own: that is how to see what the published one will look like before anything is published. `python3 ci/gate.py result.json --badge b.json` prints the same URL.

The action commits it nowhere. To show it, serve the file where shields.io can read it. GitHub Pages does that without a commit: the measuring job hands the badges on as an artifact, and a job of its own on the default branch deploys them. In the workflow above that is the `badge` line, the step after it and the second job:

```yaml
jobs:
  conformance:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: make
      - uses: lejmr/zig-hocon/conformance@conformance-latest
        with:
          command: ./ci/hocon-adapter.sh
          mode: both
          baseline: ci/hocon-conformance.spec.json
          badge: badges/hocon.json        # and badges/hocon.spec.json
      - uses: actions/upload-pages-artifact@v5
        if: ${{ !cancelled() }}           # a score that fell is a badge too
        with:
          path: badges

  badges:
    if: ${{ !cancelled() && github.ref_name == github.event.repository.default_branch }}
    needs: conformance
    runs-on: ubuntu-latest
    permissions:
      pages: write
      id-token: write
    environment: github-pages
    steps:
      - uses: actions/deploy-pages@v5
```

```markdown
![HOCON conformance](https://img.shields.io/endpoint?url=https://<owner>.github.io/<repo>/hocon.json)
![HOCON conformance, the specification alone](https://img.shields.io/endpoint?url=https://<owner>.github.io/<repo>/hocon.spec.json)
```

This needs Pages set to "GitHub Actions" in the repository's settings, and it replaces what Pages served before: a repository that has a site there puts the badges into that site's build instead.

zig-hocon runs it this way itself, on `@conformance-latest`, for its CLI and its Python package, against the spec: [hocon-conformance.yml](../.github/workflows/hocon-conformance.yml), and the badges at the top of [its README](../README.md).

## Versions

A version of the suite says what a run of the same parser can do to its score:

- **patch** (1.0.0 → 1.0.1): nothing a run scores changes. Wording, a `why`, the documents, a fix to the runner that no verdict depends on.
- **minor** (1.0 → 1.1): new cases, new options for `run.sh` and the action, new fields in the report, and an `also_valid` that admits another answer. A passing case keeps passing; a baseline still compares.
- **major** (1 → 2): an existing case expects something else, or is renamed or removed; an option, an input or a field of the report changes or goes; the adapter's contract changes. A score can move either way and a baseline should be measured again.

Until 1.0.0 the suite is still settling: a 0.x minor release (0.9 → 0.10) may do what a major one does, and CHANGELOG.md says when it did.

`suite_version` in a report names the release it was scored against, and `suite_digest` the exact cases. CHANGELOG.md has what each release changed.

## Layout

One directory per heading of the specification. The directory name is readable; the exact heading is the `spec` anchor every sidecar in it carries, and `maintaining/SECTIONS.md` is the map between the two. Inside, one case per pair of files:

```
suite/<spec-section>/<nnn>-<name>.conf    the input, verbatim
suite/<spec-section>/<nnn>-<name>.json    what it must produce
```

A case that needs more than one file — anything with `include` — is a directory instead:

```
suite/<spec-section>/<nnn>-<name>/main.conf    the input; this is what gets parsed
suite/<spec-section>/<nnn>-<name>/main.json    what it must produce
suite/<spec-section>/<nnn>-<name>/*             fixtures main.conf includes (.conf, .json, .properties)
```

A runner hands your adapter the path to `main.conf`; includes resolve beside it. Where a fixture needs an absolute path, as `include url("file:…")` does, it writes `@CASE_DIR@`: the runner then hands your adapter a copy of the case directory with `@CASE_DIR@` replaced by that copy's absolute path. A case that needs environment variables lists them in the sidecar as `"env": {"NAME": "value"}`, and the runner sets them for your adapter.

`maintaining/SECTIONS.md` maps every heading of the spec to its directory, or to the reason it has no observable parse behaviour. `maintaining/FINDINGS.md` records what the stage-5 review found, much of it fixed since; `maintaining/COVERAGE.md` lists the rules no case checks yet.

## The sidecar

```json
{
  "spec": "HOCON.md#duplicate-keys-and-object-merging",
  "why": "what rule this case pins down, and how the input gets from it to the result",
  "expect": {"a": {"b": 1, "c": 2}}
}
```

`expect` is what the **specification** requires, not what any implementation does — see "Tie-break" in `maintaining/PROCESS.md`. A case that must be **rejected** carries no `expect`:

```json
{
  "spec": "HOCON.md#path-expressions",
  "why": "an empty path element is only legal written as \"\"",
  "error": "BadPath"
}
```

`error` is documentation, not an assertion — messages differ per implementation, so a runner asserts only that parsing failed.

A row where the reference implementation and the spec part ways carries `"java": "diverges" | "unsupported" | "lenient"` and, next to it, `"java_expect"` or `"java_error"` — what lightbend/config does with that same input. Those rows are the reason the suite exists; `maintaining/PROCESS.md` has the table of which kind means what.

Where the spec allows more than one answer, `"also_valid"` lists the others, and an output matching `expect` or any of them passes. `"rejected"` in the list lets an error pass too:

```json
{
  "spec": "HOCON.md#examples-of-self-referential-substitutions",
  "why": "the order a and b resolve in is undefined: both 1, both 2 or an error are all allowed, but a and b must agree",
  "expect": {"a": 1, "b": 1},
  "also_valid": [{"a": 2, "b": 2}, "rejected"]
}
```

A row carrying `"review"` is an open question for a human. It is neither a pass nor a failure. `--text` lists such rows apart from the failing ones, and they alone do not make `run.sh` exit 1.

Two directories assert features the specification only permits: `include-file-formats` (other formats, basename probing: "implementations may support") and `substitution-fallback-to-environment` together with `list-values-from-environment-variables` ("implementations may search external sources"). An implementation without them is still conformant; it fails those rows knowingly, and `--only` can leave them out.

`"resolve": true` marks a case that only means anything once substitutions are resolved. Resolve them always and it makes no difference to you.

## Readings the suite takes

Where the spec leaves room, the suite takes one reading and says so here, so a disagreement is with a stated choice and not a hidden one. Where lightbend/config is catching up, the row's `java_since` (or the `why`) names the upstream PR; those links are also listed under each reading.

- **A value that starts like a number** is a number only when it is one in JSON (L120, "allowed number formats matches JSON"); otherwise the longest JSON number at the start followed by text, as `10.0bar` is the number `10.0` then `bar` (L260-261). Settled: `01`, `1.`, `-.33`, `-0033`, `08080` and `127.0.0.1` are the text they were written as, and so are `-Xmx2g` and `1.2.3` — not an error on the letter of L272, and not lightbend/config's lenient number parser (`01` → `1`, marked `java: diverges`). That lenience is a tokenizer by-product upstream leaves for compatibility ([lightbend/config#861](https://github.com/lightbend/config/pull/861) aligns `-.33` with `.33` as text and names leading zeros / trailing dots out of scope on purpose), not a HOCON rule. The same reading decides keys before `+=`: after a completed JSON number (or non-number text such as `1e`), `+=` is the field separator (L720+), so `3+=[]` and `1e+=1` are the keys `"3"` and `"1e"` (path-expressions/024) — not a separate open case; lightbend/config's Parse is the same by-product eating `+` as an exponent. Rows: unchanged-from-json/009-014, 032, 033, unquoted-strings/033, substitutions/043, path-expressions/024, 025.
- **The order two fields resolve in** is undefined, and either order's result or an error is allowed (L866-881): a cycle through optionals is broken at the optional that closes it (L660-661, L714-716), memoized (L884-888). A row expects one order's result and lists the others in `also_valid`, with `"rejected"`. Where every order comes to the same answer, the row has that one alone and an error fails. lightbend/config resolves the keys at the root in the order of a hash of their names, so on some of those rows it answers or fails by what the keys are called; a row records what it does with the names written there (plus-equals-field-separator/022, 030, self-referential-examples/039, 045).
- **What hides a substitution** is "a value that could not be merged with it (by a non-object value)", and it is then never evaluated (L778-779), when that is known no matter what the substitution resolves to (L785-787). Only two objects merge (L190-191, L207-213). A list written out is a list whatever is in it, so any later value hides it unevaluated, an object too (self-referential-examples/015, 021, 055, 056). lightbend/config does the same under an object written out with nothing below the list, and evaluates the list when the object arrives through a substitution or holds one, or when a scalar is below the list ([lightbend/config#865](https://github.com/lightbend/config/issues/865)). What a concatenation with a substitution in it comes to depends on that substitution (L387-389), so under an object it is evaluated, and its error is an error (051-053, 067), as in lightbend/config 1.4.10
- **An undefined optional next to one other value** adds nothing, and the value keeps its type: `${?x}42` is `42` (L376, L636-637). An object or array next to leftover text is still an error (L373-374, L384-385); lightbend/config 1.4.9 drops that text silently, and [lightbend/config#862](https://github.com/lightbend/config/pull/862) (in 1.4.10) makes it a `WrongType` — also in self-referential-examples/043, when the cycle resolves to an object then `x`.
- **Substitutions in an included file** are looked up at the fixed-up path first, then at the original path (L1043-1049). Settled in two halves: (a) when an included optional vanishes without a cycle (`x.y = ${?nope}` then `a = ${x.y}` / `${?x.y}`), the original path must still be tried — so with a root `x.y = 0`, `a` is `0` (include-substitution/009, 011, 014). lightbend/config 1.4.9 ends the lookup instead (and 014 even depends on the name of an unrelated key); that is a bug, not HOCON, and [lightbend/config#863](https://github.com/lightbend/config/pull/863) (open) fixes it to this reading. (b) a self-reference looks back at the fixed-up path only — the original-path fallback is for referring to the application's root config, which a field referring to itself does not — so `a += 2` included at `k` is `k.a = [2]` (025, 027, 028, which take the literal reading, falling back, in `also_valid`); lightbend/config already matches, and #863 keeps a swallowed cycle from falling back.

## Published results

`reports/` holds one JSON per implementation and mode, produced by `run.sh` and committed. The table below and the page at `report.html`, which the repository's top-level README links to, is rendered from those files and nothing else — an implementation appears there because its result file is committed.

```sh
python3 conformance/maintaining/report.py          # re-render from reports/
```

Drop your own result into `reports/` and the local report picks it up.

<!-- conformance:start -->
<!-- generated by conformance/maintaining/report.py — do not edit by hand -->

| implementation | against this suite's reading of the spec | against lightbend/config 1.4.10 |
|---|---|---|
| lightbend/config <sub>1.4.10</sub> ¹ | 88.5% (521/589) | 100% (589/589) |
| hocon.rs <sub>hocon 0.9.0 (Rust)</sub> ¹ | 64.8% (381/588) | 65.6% (386/588) |
| hocon2 <sub>hocon2 0.6.3</sub> ¹ | 81.0% (476/588) | 74.5% (438/588) |
| pulse-pyhocon <sub>pulse-pyhocon 0.2.1</sub> ¹ | 65.3% (384/588) | 61.4% (361/588) |
| py.hocon <sub>hocon-parser 1.14.2 (Python)</sub> ¹ | 79.3% (466/588) | 81.5% (479/588) |
| pyhocon <sub>pyhocon 0.3.63</sub> ¹ | 64.5% (379/588) | 61.9% (364/588) |
| rs.hocon <sub>hocon-parser 1.14.2 (Rust)</sub> ¹ | 78.7% (463/588) | 80.8% (475/588) |
| zig-hocon <sub>zig-hocon code@4ee8ba5</sub> | 100% (589/589) | 88.5% (521/589) |

¹ Measured on an older version of the suite, with 588 or 589 cases (it has 589 now), and scored out of the cases it had then.

Which parsers the table has:

- lightbend/config and zig-hocon
- pyhocon
- every other Python library with a HOCON parser of its own, not a wrapper around pyhocon, above 60 % against the spec
- the best-scoring Rust parser, and `hocon`, the Rust crate of that name

The others measured, and why they are left out: [below](#not-in-the-table).

<!-- conformance:end -->

## Not in the table

The published table keeps pyhocon, every Python parser of its own above 60 % against the spec, the best Rust one, and `hocon`, the Rust crate of that name, measured with its strict loader (the default one never fails); its repository is archived since 2023, and non-ASCII whitespace makes it panic. These were measured too and left out:

- **hocon-rs 0.2.0** (Rust, mikai233/hocon-rs): 448/588 (76.2 %) against the spec, behind rs.hocon (463/588, 78.7 %).
- **hocon_** (Rust, pepa65): a republished fork of `hocon` 0.9.0, not measured on its own.
- **pyhocon-fix 0.0.4** (Python, 2018) and **dd-pyhocon 0.3.61** (Python, 2023): forks of pyhocon, within two cases of it on the 445-case suite of 2026-10-18 (316 and 314), not measured again; dd-pyhocon hangs on one merge-stack case.
- Not parsers of their own: `hocon` 0.3.0, `hocon-validator`, `pytyped-hocon`, `pyhocon-dantic` and `dataconf` wrap pyhocon; `atomr` (Rust/PyO3) builds its `Config` from TOML or a dict and parses no HOCON; chris-martin/hocon-python (2015) is an unfinished port of lightbend/config.

## Reusing this

BSD 3-Clause, like the rest of the repository. Take a release, run the GitHub Action or vendor the directory, keep the licence, and tell us what broke — a case that is wrong about the spec is worth more to us as a bug report than a passing score is.
