"""Post one summary per completed PR run using only default-branch code."""

import json
import os
import tempfile
from pathlib import Path

from scripts.reports.artifacts import (
    REPOSITORY,
    api,
    attempt_started,
    current_pr,
    download,
    pages,
    run_url,
)
from scripts.reports.summary import summarize


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    run = api(f"repos/{REPOSITORY}/actions/runs/{int(event['workflow_run']['id'])}")
    if run["event"] != "pull_request":
        return
    pr = current_pr(run)
    if pr is None:
        return
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        if not download(run["id"], "check-reports", root, not_before=attempt_started(run)):
            return
        marker = f"<!-- report-run:{run['id']}:{run['run_attempt']} -->"
        comments = pages(f"repos/{REPOSITORY}/issues/{pr['number']}/comments")
        if any(
            marker in item["body"] and item["user"]["login"] == "github-actions[bot]"
            for item in comments
        ):
            return
        body = (
            marker
            + "\n"
            + summarize(root)
            + f"\n[Run and downloadable reports]({run_url(run['id'])})\n"
        )
        api(f"repos/{REPOSITORY}/issues/{pr['number']}/comments", data={"body": body})


if __name__ == "__main__":
    main()
