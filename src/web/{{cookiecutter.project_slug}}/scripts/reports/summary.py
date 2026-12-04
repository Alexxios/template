"""Summarize existing builder JSON as plain Markdown; never execute artifacts."""

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def summarize(root: Path) -> str:
    lines = [
        "<!-- workspace-check-results -->",
        "### Workspace check results",
        "",
        "Scope | Tests | Lint",
        "--- | --- | ---",
    ]
    found = False
    failures = []
    for path in sorted(root.glob("**/summary.json")):
        scope = path.parent.relative_to(root).as_posix()
        if not re.fullmatch(r"(?:integration|(?:services|libs)/[a-z][a-z0-9_]*)", scope):
            continue
        try:
            data = json.loads(path.read_text())
            badges = data["badges"]

            def safe(value):
                return re.sub(r"[^a-zA-Z0-9 .%_-]", " ", str(value)[:100])

            lines.append(
                f"{scope} | {safe(badges['tests']['message'])} | {safe(badges['lint']['message'])}"
            )
            found = True
            junit = path.with_name("junit.xml")
            if junit.exists() and junit.stat().st_size <= 2_000_000:
                document = junit.read_text()
                if "<!DOCTYPE" not in document:
                    for case in ET.fromstring(document).iter("testcase"):
                        if (
                            case.find("failure") is not None or case.find("error") is not None
                        ) and len(failures) < 20:
                            failures.append(
                                f"- {scope}: {safe(case.get('classname', ''))}.{safe(case.get('name', ''))}"
                            )
        except OSError, ValueError, KeyError, TypeError, ET.ParseError:
            continue
    if not found:
        lines.append("No result summaries are available for this run.")
    if failures:
        lines += ["", "Failed tests (up to 20):", "", *failures]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(summarize(Path(sys.argv[1])), end="")
