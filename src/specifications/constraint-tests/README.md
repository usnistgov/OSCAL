# Constraint test instances

Small OSCAL instances that exercise Metaschema constraints defined in `src/metaschema`.
Files named `valid-*` must validate with no constraint findings. Files named `invalid-*` must fail
with exactly the constraint ids listed for them in `expected.json`.

The current set covers the reference constraints added for usnistgov/OSCAL#2296:

- `assessment-results/`: a finding or risk must reference an observation that exists, a finding must
  reference a risk that exists, observation and risk UUIDs must be unique, response UUIDs must be
  unique within a risk, and a risk log entry must reference a response defined in the same risk. The
  response and risk log checks are defined on the shared `risk` assembly, so they also apply to risks
  in a POA&M.

## Running

The runner validates each instance against the module in this branch, not the module compiled into
the CLI. It needs Python 3 and either `oscal-cli` (preferred, because it provides OSCAL-specific
Metapath functions such as `has-oscal-namespace`) or `metaschema-cli`, both from the
metaschema-framework project.

```sh
python3 run_constraint_tests.py /path/to/oscal-cli metaschema
```

Each instance is reported as `PASS`, `FAIL` (a different set of constraint ids than expected) or
`ERROR` (the validation did not run cleanly). The exit code is non-zero unless every instance passes.

An `ERROR` is never counted as a pass. oscal-cli 3.2.0 reports a constraint whose expression fails to
evaluate (an unknown function, a syntax error, a division by zero) as an ordinary finding under that
constraint's own id, with exit code 1 and `executionSuccessful: true`, so the finding alone can look
like the expected result. The runner treats any of these as an execution error: an exit code other
than 0 or 1, no SARIF report, a report with no runs, an invocation that is not marked successful, a
result whose message says the constraint "resulted in an unexpected error", or a Java stack trace in
the CLI output.

The runner needs a CLI whose `validate-content` command writes SARIF with `-o`. The
usnistgov/oscal-cli 1.0.x line does not have that option; there every instance reports `ERROR`.

## Testing the runner

```sh
python3 test_runner.py                                 # classification checks only
python3 test_runner.py /path/to/oscal-cli metaschema   # also the mutation checks
```

The mutation checks first run the unchanged suite as a control, then break the risk log assertion
(`oscal-risk-log-related-response-defined`) in a temporary copy of `src/metaschema` in three ways: an
unknown function, a syntax error, and a division by zero raised only for the response UUID in
`invalid-risk-log-missing-response.json`. In each case that instance must be reported as `ERROR`. The
third case leaves both valid instances clean, so only the runner's error handling can catch it.

The "unexpected error" message check depends on the CLI's wording. If a later CLI changes it, the
stack-trace check still catches these mutations, and the classification check for the message shows
which signal was lost.
