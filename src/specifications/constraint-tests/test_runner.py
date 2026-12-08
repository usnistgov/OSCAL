#!/usr/bin/env python3
"""Regression tests for run_constraint_tests.py.

Usage:
  python3 test_runner.py                                # classification tests only, no CLI needed
  python3 test_runner.py /path/to/oscal-cli metaschema  # also the mutation tests against a real CLI

The classification tests feed execution_errors() the outputs a CLI can produce when a validation
does not run cleanly, and check that each is reported as an error rather than a result.

The mutation tests break the risk log assertion (oscal-risk-log-related-response-defined) in a
temporary copy of src/metaschema and run the whole suite against it. A broken expression must never
let invalid-risk-log-missing-response.json pass, even though the CLI reports the evaluation error
under that constraint's own id. The conditional division-by-zero case leaves both valid instances
clean, so only the runner's error classification can catch it.
"""
import io
import pathlib
import shutil
import sys
import tempfile

import run_constraint_tests as runner

RISK_LOG_TEST = "(@response-uuid || '') = ../../../response/@uuid"
MUTATIONS = {
    "unknown function": "no-such-fn(@response-uuid) = ../../../response/@uuid",
    "syntax error": "(@response-uuid || '') = = ../../../response/@uuid",
    "division by zero for one instance only": (
        "if (@response-uuid = '00000000-0000-4000-8000-000000000000') then (1 div 0 = 0) "
        "else ((@response-uuid || '') = ../../../response/@uuid)"
    ),
}
TARGET_CASE = "assessment-results/invalid-risk-log-missing-response.json"
RULE = "oscal-risk-log-related-response-defined"


def sarif(results=(), execution_successful=True, invocations=True):
    run = {"tool": {"driver": {"rules": []}}, "results": list(results)}
    if invocations:
        run["invocations"] = [{"executionSuccessful": execution_successful}]
    return {"runs": [run]}


def finding(text):
    return {"ruleId": RULE, "kind": "fail", "level": "error", "message": {"text": text}}


ORDINARY = finding("The related response 'x' must reference a response defined in the same risk.")
EVAL_ERROR = finding(
    f"A expect constraint with id '{RULE}', matching the item at path '/a', "
    "resulted in an unexpected error. FOAR0001: Division by zero"
)
STACK = "dev.metaschema.core.metapath.function.ArithmeticFunctionException: FOAR0001\n\tat dev.metaschema.X.divide(X.java:1)\n"


def classification_cases():
    clean = [
        ("valid instance", 0, "", sarif()),
        ("ordinary finding", 1, "one line of findings\n", sarif([ORDINARY])),
    ]
    broken = [
        ("exit code 6", 6, "", sarif([ORDINARY])),
        ("executionSuccessful false", 1, "", sarif([ORDINARY], execution_successful=False)),
        ("executionSuccessful missing", 1, "", {"runs": [{"invocations": [{}], "results": [ORDINARY]}]}),
        ("no invocation record", 1, "", sarif([ORDINARY], invocations=False)),
        ("no runs", 0, "", {"runs": []}),
        ("runs key absent", 0, "", {}),
        ("no SARIF report", 1, "", None),
        ("unexpected-error message", 1, "", sarif([EVAL_ERROR])),
        ("Java stack trace with an ordinary finding", 1, STACK, sarif([ORDINARY])),
    ]
    return clean, broken


def run_classification_tests():
    failures = 0
    clean, broken = classification_cases()
    for name, code, output, report in clean:
        errors = runner.execution_errors(code, output, report)
        ok = errors == []
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  classify clean: {name}  errors={errors}")
    for name, code, output, report in broken:
        errors = runner.execution_errors(code, output, report)
        ok = errors != []
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  classify error: {name}  errors={errors}")
    return failures


def run_mutation_tests(cli):
    # Control: the unmutated suite must pass in full, or an ERROR below proves nothing about the
    # mutation (a CLI that cannot start reports ERROR for every case).
    log = io.StringIO()
    control = runner.run_suite(cli, runner.METASCHEMA_DIR, out=log)
    if any(v != "PASS" for v in control.values()):
        print(f"FAIL  control: the unmutated suite does not pass, so the mutation tests cannot run\n{log.getvalue()}")
        return 1
    print(f"PASS  control: unmutated suite ({log.getvalue().strip().splitlines()[-1]})")
    failures = 0
    common = "oscal_assessment-common_metaschema.xml"
    for name, expr in MUTATIONS.items():
        with tempfile.TemporaryDirectory() as tmp:
            mdir = pathlib.Path(tmp) / "metaschema"
            shutil.copytree(runner.METASCHEMA_DIR, mdir)
            path = mdir / common
            text = path.read_text()
            old = f'test="{RISK_LOG_TEST}"'
            if text.count(old) != 1:
                print(f"FAIL  mutation {name}: risk log assertion not found once in {common}")
                failures += 1
                continue
            path.write_text(text.replace(old, f'test="{expr}"'))
            log = io.StringIO()
            outcomes = runner.run_suite(cli, mdir, out=log)
        ok = outcomes.get(TARGET_CASE) == "ERROR" and "ERROR" in outcomes.values()
        failures += not ok
        summary = log.getvalue().strip().splitlines()[-1]
        print(f"{'PASS' if ok else 'FAIL'}  mutation {name}: {TARGET_CASE} -> {outcomes.get(TARGET_CASE)} ({summary})")
    return failures


def main(argv):
    failures = run_classification_tests()
    if argv:
        failures += run_mutation_tests(argv)
    else:
        print("mutation tests skipped: no CLI given")
    print(f"{'OK' if not failures else 'FAILED'}: {failures} failing")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
