# Changelog

What changed for someone running the HOCON conformance suite on their parser: the cases, `run.sh`, the report it prints and the GitHub Action. The suite is released apart from zig-hocon, as `conformance-vX.Y.Z`; README.md, "Versions", says what a major, a minor and a patch release may change.

## [Unreleased]

### Added

- The suite is released on its own: a tag `conformance-vX.Y.Z`, a GitHub release with `hocon-conformance-X.Y.Z.tar.gz` and its SHA-256, `conformance-vX`, which follows the newest X.y.z, and `conformance-latest`, which follows the newest release: pin a release, follow a major one, or take the latest. The tarball holds the 589 cases, `run.sh`, the CI gate, the example adapter and the documents the cases point at; it needs a POSIX shell and python3, nothing from zig-hocon.
- A GitHub Action, `uses: lejmr/zig-hocon/conformance@conformance-v1` with `command:` your adapter: it runs the suite, writes the result to the job summary and fails the job on a case that passed in a `baseline` report and fails now, below `min-percent`, or, with neither, on any failing case. Outputs: `passed`, `total`, `percent`, `failed`, `regressions`, `improvements`, `report` and `suite-version`, the release a floating ref stood for. The step only measures; it commits, pushes and publishes nothing.
- `ci/gate.py`, the decision the action makes, for any CI: `python3 ci/gate.py result.json --baseline last.json`, exit 1 on a regression, with a Markdown summary on request.
- A badge of the score, `HOCON | 97.3% spec` or `HOCON | 84.6% java`: the action writes it as a shields.io endpoint file (input `badge`, `badge-label`; output `badge`), `ci/gate.py --badge` for any CI, and `badges/` holds one for every result published here, so `https://img.shields.io/endpoint?url=…/conformance/badges/<implementation>.<spec|java>.json` picks the implementation and the bar in the URL.
- The report `run.sh` prints names the release it was scored against: `"suite_version"`, `unreleased` in a checkout between releases, where `suite_digest` tells one set of cases from another.
