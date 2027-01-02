# Learn LedgerFlow
M01 defines the problem and design. M02 implements synthetic sources, snapshot checks and PostgreSQL analysis. [M03](../ingestion.md) covers incremental intake and recovery. [Progress](../../PROGRESS.md) separates verified work from later milestones.

See the [M01–M02 retrospective](../m01-m02.md) for source history, acceptance cases and verified results.

[M04 lakehouse guide](../lakehouse.md) connects the committed runs to Bronze and Silver. Consult its verification boundary before presenting results.

## Recommended order
| Step | Guide | Question to answer |
|---|---|---|
| 1 | [Concepts](concepts.md) | Where did ₹424.90 go? |
| 2 | [Architecture explained](architecture-explained.md) | Which data goes where? |
| 3 | [Technology choices](why-these-technologies.md) | What alternatives would change the design? |
| 4 | [Commands](commands-cheatsheet.md) | How do I reproduce the examples? |
| 5 | [Code walkthrough](code-walkthrough.md) | How does a capture become a result? |
| 6 | [SQL queries](important-sql-queries.md) | How can two payments share a credit? |
| 7 | [Failure scenarios](failure-scenarios.md) | What is rejected or flagged? |
| 8 | [Debugging notes](debugging-notes.md) | How can I isolate a mismatch? |
| 9 | [Exercises](hands-on-exercises.md) | Can I predict and verify the results? |
| 10 | [Interview questions](interview-questions.md) | Can I defend the choices? |
| 11 | [Presentation](project-presentation.md) | How do I explain the project to different audiences? |

Start with the fixed nine orders. Use the configurable sample only where specified. All examples are synthetic. Run commands from the LedgerFlow root.

For M05, start with the [worked cash bridge and input contract](../reconciliation.md), then follow steps 4–10 to inspect S5, S7 and P10. Finish by explaining why a missing deposit has no confirmed loss.
