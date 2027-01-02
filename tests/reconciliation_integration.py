"""Use the existing lab session. No second Spark startup or live database."""
import sqlite3
from contextlib import closing

from reconciliation.engine import reconcile
from reconciliation.inputs import facts


def demonstrate(spark, root, first, second, bank):
    db = root / "reconciliation.sqlite"
    original = facts(spark, root, "initial", first, bank)
    corrected = facts(spark, root, "corrected", second, bank)

    def report(label, inputs, stamp):
        run, totals = reconcile(db, "operational", stamp, inputs)
        print(label, stamp, totals)
        return run, totals

    _, early = report("At deadline", original, "2027-01-02T06:07Z")
    assert early["pending"] == 58620 and early["overdue"] == 19540
    _, later = report("Overdue", original, "2027-01-02T06:08Z")
    assert later["overdue"] == 78160
    final = "2027-01-03T00:00Z"
    key, base = report("Operational baseline", original, final)
    assert (base["gross"], base["fees"], base["refunds"], base["expected"], base["received"],
            base["matched"], base["confirmed"], base["explained"], base["unexplained"]) == (
                450000, 10350, 12500, 427150, 407510, 5, 100, 100, 0)
    new, revised = report("Corrected", corrected, final)
    assert revised["gross"] == 451600 and revised["unassigned"] == 1
    # P10 predates the first rate. P1's higher expected fee offsets two paise of S5.
    assert revised["expected"] is None and revised["fees"] is None
    assert (revised["confirmed"], revised["explained"], revised["unexplained"]) == (198, 98, 100)
    assert reconcile(db, "operational", final, original) == (key, base)
    with closing(sqlite3.connect(db)) as con:
        assert set(con.execute("""SELECT reason FROM reconciliation_exceptions
            WHERE run_id=? AND payment_id='P10'""", (new,))) == {
                ("UNKNOWN_FEE_RULE",), ("MISSING_SETTLEMENT",)}
        assert con.execute("SELECT count(*) FROM reconciliation_runs").fetchone() == (4,)
        assert con.execute("SELECT run_id FROM current_runs").fetchone() == (new,)
        assert con.execute("""SELECT status,late FROM settlement_reconciliation
            WHERE run_id=? AND settlement_id='S7'""", (key,)).fetchone() == ("MATCHED", 1)
        assert con.execute("""SELECT captures,actual FROM settlement_reconciliation
            WHERE run_id=? AND settlement_id='S8'""", (key,)).fetchone() == (2, 146550)
    print("PASS: scoped Silver reconciliation, late resolution, revised payment and replay")
