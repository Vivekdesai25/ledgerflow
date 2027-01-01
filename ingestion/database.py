"""One psql session inside the selected local test container. No host port or driver."""
import json
import os
import re
import subprocess
from contextlib import contextmanager


def literal(value):
    # Only ASCII hex reaches the psql command parser, including for multiline inputs.
    if value is None:
        return "NULL"
    return f"convert_from(decode('{str(value).encode().hex()}','hex'),'UTF8')"


class Database:
    def __init__(self, process):
        self.process = process

    def query(self, sql):
        """Queries must return one JSON value per line or no output."""
        p = self.process
        p.stdin.write(sql + ";\n\\echo END_RESULT\n")
        p.stdin.flush()
        result = []
        for line in p.stdout:
            if line == "END_RESULT\n":
                return result
            result.append(json.loads(line))
        p.wait()
        raise RuntimeError("database session ended, inspect audit before retry")


@contextmanager
def session():
    container = os.environ.get("LEDGERFLOW_CONTAINER", "")
    if not re.fullmatch(r"[a-f0-9]{64}", container):
        raise ValueError("set LEDGERFLOW_CONTAINER to the full isolated container ID")
    cmd = ["docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
           "-U", "postgres", "-d", "ledgerflow_m03"]
    with subprocess.Popen(cmd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        db = Database(proc)
        try:
            db.query("SET TIME ZONE 'UTC'")
            yield db
        finally:
            proc.stdin.close()
