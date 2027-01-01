# Failure scenarios and safe recovery
These are synthetic cases. An observed discrepancy can be a valid test result. An invalid relationship can prevent evaluation entirely.

| Signal | Current behavior | Investigation and recovery |
|---|---|---|
| E4 delivered twice | [Checker](../../generators/checks.py) reports E4 once. Capture P4 counts once. | Compare payloads. A conflicting delivery raises an error. Preserve both inputs and resolve the source conflict before rerunning. |
| Refund total above capture | refund_totals raises excessive refund. | Sum succeeded rows for that payment. Correct the synthetic input and rerun [refund tests](../../tests/test_source.py). |
| Unknown raw status | The [invalid event](../../tests/fixtures/invalid_event.json) triggers invalid gateway event. | Check the status contract. Keep invalid data outside operational tables. |
| S3 absent from bank | Missing after the deadline. | Verify statement coverage and the exact reference. Never fabricate a zero deposit. |
| Second allocation of P8 | PostgreSQL rejects a unique key violation. | Inspect existing allocation before retrying. Use a fresh test database for a fresh seed. |

The [SQL negative tests](../../tests/constraints.sql) catch specific errors in nested blocks. If an invalid write succeeds, the test raises its own exception. This distinguishes expected rejection from an unrelated SQL failure.

**Recovery boundary** · Today recovery means correcting the input or test setup and rerunning a snapshot. Durable rejects, checkpoint restart and automatic replay are planned.
