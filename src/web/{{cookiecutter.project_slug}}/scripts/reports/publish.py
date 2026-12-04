"""Assemble a bounded Pages snapshot using trusted code and report artifacts only."""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from scripts.reports.artifacts import REPOSITORY, api, attempt_started, current_pr, download, pages

MAX_AGE = 14 * 86400
MAX_PREVIEWS = 20


def prune(site: Path, open_numbers: set[int], now: float):
    directory = site / "pr"
    directory.mkdir(parents=True, exist_ok=True)
    retained = []
    for child in directory.iterdir():
        try:
            metadata = json.loads((child / "preview.json").read_text())
            created = float(metadata["created"])
        except OSError, ValueError, KeyError, TypeError:
            created = 0
        if (
            not child.name.isdigit()
            or int(child.name) not in open_numbers
            or now - created > MAX_AGE
        ):
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        else:
            retained.append((created, child))
    for _, child in sorted(retained, reverse=True)[MAX_PREVIEWS:]:
        shutil.rmtree(child)


def prepare(site: Path, event: dict):
    previous = pages(
        f"repos/{REPOSITORY}/actions/workflows/publish-previews.yml/runs?status=success",
        "workflow_runs",
    )
    for run in previous:
        if download(run["id"], "hosted-site", site):
            break
    published = ""
    run = event.get("workflow_run")
    if run:
        run = api(f"repos/{REPOSITORY}/actions/runs/{int(run['id'])}")
        repository = api(f"repos/{REPOSITORY}")
        # Never publish fork content. No PR checkout/install/build happens here.
        if run["head_repository"]["full_name"] == REPOSITORY:
            with tempfile.TemporaryDirectory() as temporary:
                incoming = Path(temporary) / "incoming"
                if (
                    run["event"] in {"push", "workflow_dispatch"}
                    and run["head_branch"] == repository["default_branch"]
                ):
                    if download(
                        run["id"], "site-bundle", incoming, not_before=attempt_started(run)
                    ):
                        for child in site.iterdir() if site.exists() else []:
                            if child.name != "pr":
                                shutil.rmtree(child) if child.is_dir() else child.unlink()
                        site.mkdir(parents=True, exist_ok=True)
                        shutil.copytree(incoming, site, dirs_exist_ok=True)
                elif run["event"] == "pull_request":
                    pr = current_pr(run)
                    if (
                        pr
                        and pr["head"]["repo"]["full_name"] == REPOSITORY
                        and download(
                            run["id"], "check-reports", incoming, not_before=attempt_started(run)
                        )
                    ):
                        target = site / "pr" / str(int(pr["number"]))
                        shutil.rmtree(target, ignore_errors=True)
                        shutil.copytree(incoming, target)
                        (target / "preview.json").write_text(
                            json.dumps({"created": time.time(), "sha": run["head_sha"]})
                        )
                        published = f"pr/{pr['number']}/"
    open_numbers = {int(pr["number"]) for pr in pages(f"repos/{REPOSITORY}/pulls?state=open")}
    prune(site, open_numbers, time.time())
    if not (site / "index.html").exists():
        (site / "index.html").write_text(
            "<!doctype html><title>Reports</title><p>Default branch documentation has not been published yet.</p>"
        )
    if published and not (site / published).is_dir():
        published = ""
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.write(f"preview={published}\n")
        output.write(f"default-ready={str((site / 'reports/index.html').is_file()).lower()}\n")


def comment():
    url = os.environ["PAGE_URL"].rstrip("/")
    preview = os.environ["PREVIEW"]
    number = int(preview.split("/")[1])
    if urlparse(url).scheme != "https" or any(character in url for character in "\n\r()<>"):
        raise ValueError("Invalid Pages deployment URL")
    pr = api(f"repos/{REPOSITORY}/pulls/{number}")
    metadata = json.loads((Path("published-site") / preview / "preview.json").read_text())
    if pr["state"] != "open" or pr["head"]["sha"] != metadata["sha"]:
        return
    api(
        f"repos/{REPOSITORY}/issues/{number}/comments",
        data={
            "body": f"[Published report preview]({url}/{preview}) for `{metadata['sha'][:12]}`. "
            "Expires after 14 days or when this PR closes."
        },
    )


if __name__ == "__main__" and "--comment" in sys.argv:
    comment()
elif __name__ == "__main__":
    prepare(Path("published-site"), json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()))
