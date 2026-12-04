"""Semgrep fixtures, not executable application code."""
import os
import ssl
import subprocess

import httpx
from sqlalchemy import text

# ruleid: disabled-tls-verification
httpx.get("https://example.test", verify=False)
# ruleid: disabled-tls-verification
ssl._create_unverified_context()
# ok: disabled-tls-verification
httpx.get("https://example.test", verify=True)
# ok: disabled-tls-verification
ssl.create_default_context()
# ok: disabled-tls-verification
validate_business_rule(verify=False)

# ruleid: shell-command
subprocess.run("echo value", shell=True)
# ruleid: shell-command
os.system("echo value")
# ok: shell-command
subprocess.run(["echo", "value"], check=True)
# ok: shell-command
subprocess.run(["echo", "value"], shell=False, check=True)

value = "example"
# ruleid: interpolated-sql
text(f"SELECT '{value}'")
# ruleid: interpolated-sql
text("SELECT '%s'" % value)
# ruleid: interpolated-sql
text("SELECT '{}'".format(value))
# ok: interpolated-sql
text("SELECT :value").bindparams(value=value)
# ok: interpolated-sql
text("SELECT 1")

# ruleid: interpolated-sql
connection.exec_driver_sql(f"SELECT '{value}'")
# ok: interpolated-sql
connection.exec_driver_sql("SELECT %s", (value,))
