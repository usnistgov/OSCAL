#!/usr/bin/env python3
"""Run the constraint test instances in this directory against the OSCAL metaschema modules.

Usage:
  python3 run_constraint_tests.py [--metaschema-dir DIR] /path/to/oscal-cli metaschema
  python3 run_constraint_tests.py [--metaschema-dir DIR] /path/to/metaschema-cli

Each instance listed in expected.json is validated with `validate-content` against the matching
module in src/metaschema (or DIR), so the result reflects the constraints in this branch rather than
the ones compiled into the CLI. Prefer `oscal-cli metaschema`, which also provides OSCAL-specific
Metapath functions such as `has-oscal-namespace`.

Each instance gets one of three outcomes:
  PASS   the set of constraint ids reported in the SARIF output equals the expected set
         (an empty set means the instance must be valid)
  FAIL   the validation ran, but reported a different set of constraint ids
  ERROR  the validation did not run cleanly, so its findings cannot be trusted (see execution_errors)

ERROR is never counted as a pass: a constraint whose expression fails to evaluate can be reported
under its own id, which would otherwise look like the expected finding.
"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
METASCHEMA_DIR = HERE.parents[1] / "metaschema"
MODULES = {
    "assessment-results": "oscal_assessment-results_metaschema.xml",
    "plan-of-action-and-milestones": "oscal_poam_metaschema.xml",
}

# validate-content exits 0 when the instance is valid and 1 when it reports findings.
# Any other exit code means the validation itself did not complete.
RESULT_EXIT_CODES = {0, 1}

# oscal-cli 3.2.0 reports a constraint whose Metapath expression throws (unknown function, syntax
# error, division by zero, ...) as an ordinary SARIF result under the constraint's own id, with
# exit code 1 and executionSuccessful: true. Two signals separate it from a real finding:
#  - the result message says the constraint "resulted in an unexpected error" (observed on 3.2.0);
#  - the CLI prints a Java stack trace, which it does not do for ordinary findings.
# The message check depends on the CLI's wording, so test_runner.py keeps a regression case for it.
UNEXPECTED_ERROR_TEXT = "resulted in an unexpected error"
JAVA_STACK_FRAME = re.compile(r"^\s+at [A-Za-z_$][\w$.]*\(", re.MULTILINE)


def execution_errors(returncode, output, sarif):
    """Return the reasons a validation run cannot be trusted; an empty list means it ran cleanly.

    returncode: the CLI's exit code; output: its combined stdout and stderr;
    sarif: the parsed SARIF report, or None if no report was written.
    """
    errors = []
    if returncode not in RESULT_EXIT_CODES:
        errors.append(f"exit code {returncode}")
    if JAVA_STACK_FRAME.search(output or ""):
        errors.append("the CLI printed a Java stack trace")
    if sarif is None:
        errors.append("no SARIF report was written")
        return errors
    runs = sarif.get("runs")
    if not runs:
        errors.append("the SARIF report has no runs")
        return errors
    for run in runs:
        invocations = run.get("invocations") or []
        if not invocations:
            errors.append("a SARIF run has no invocation record")
        for invocation in invocations:
            if invocation.get("executionSuccessful") is not True:
                errors.append("executionSuccessful is not true")
        for res in run.get("results", []):
            text = res.get("message", {}).get("text", "")
            if UNEXPECTED_ERROR_TEXT in text:
                errors.append(f"{res.get('ruleId')}: {text}")
    return errors


def reported_rule_ids(sarif):
    ids = set()
    for run in sarif.get("runs", []):
        rules = run.get("tool", {}).get("driver", {}).get("rules", [])
        for res in run.get("results", []):
            if res.get("kind", "fail") != "fail":
                continue
            rule_id = res.get("ruleId")
            if rule_id is None and "ruleIndex" in res:
                rule_id = rules[res["ruleIndex"]].get("id")
            ids.add(rule_id)
    return ids


def validate(cli_prefix, module, instance):
    """Validate one instance. Returns (reported constraint ids, execution errors)."""
    with tempfile.TemporaryDirectory() as tmp:
        sarif_path = pathlib.Path(tmp) / "out.sarif"
        proc = subprocess.run(
            [*cli_prefix, "validate-content", "--no-color", "-q", "-m", str(module), "-o", str(sarif_path), str(instance)],
            capture_output=True, text=True, check=False,
        )
        sarif = None
        if sarif_path.exists():
            try:
                sarif = json.loads(sarif_path.read_text())
            except ValueError:
                sarif = None
    errors = execution_errors(proc.returncode, proc.stdout + proc.stderr, sarif)
    if errors and proc.stderr.strip():
        errors.append("stderr: " + proc.stderr.strip().splitlines()[0])
    return (reported_rule_ids(sarif) if sarif else set()), errors


def run_suite(cli, metaschema_dir=METASCHEMA_DIR, out=sys.stdout):
    """Run every case in expected.json. Returns {relative path: "PASS" | "FAIL" | "ERROR"}."""
    expected = json.loads((HERE / "expected.json").read_text())
    outcomes = {}
    for rel, want in expected.items():
        model = rel.split("/", 1)[0]
        got, errors = validate(cli, pathlib.Path(metaschema_dir) / MODULES[model], HERE / rel)
        if errors:
            outcome = "ERROR"
        else:
            outcome = "PASS" if got == set(want) else "FAIL"
        outcomes[rel] = outcome
        print(f"{outcome:5}  {rel}  expected={sorted(want)} reported={sorted(got)}", file=out)
        for err in errors:
            print(f"         {err}", file=out)
    counts = {k: list(outcomes.values()).count(k) for k in ("PASS", "FAIL", "ERROR")}
    print(f"{counts['PASS']} passed, {counts['FAIL']} failed, {counts['ERROR']} errors", file=out)
    return outcomes


def main(argv):
    args = list(argv)
    metaschema_dir = METASCHEMA_DIR
    if args[:1] == ["--metaschema-dir"]:
        if len(args) < 2:
            print(__doc__)
            return 2
        metaschema_dir = pathlib.Path(args[1])
        args = args[2:]
    if not args:
        print(__doc__)
        return 2
    outcomes = run_suite(args, metaschema_dir)
    return 0 if all(v == "PASS" for v in outcomes.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
