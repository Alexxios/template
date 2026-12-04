"""Small trusted GitHub artifact reader shared by report-only workflows."""

import io
import json
import os
import re
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")


def api(path: str, *, data=None):
    args = ["gh", "api", path]
    if data is not None:
        args += ["--method", "POST", "--input", "-"]
    result = subprocess.run(
        args, input=json.dumps(data).encode() if data else None, stdout=subprocess.PIPE, check=True
    )
    return json.loads(result.stdout)


def pages(path: str, key=None):
    result = []
    for number in range(1, 1001):
        batch = api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={number}")
        batch = batch[key] if key else batch
        result.extend(batch)
        if len(batch) < 100:
            return result
    raise RuntimeError("Refusing a truncated GitHub listing")


def extract(data: bytes, destination: Path):
    """Reject traversal, links, huge files and duplicate names before writing."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 50000 or sum(item.file_size for item in entries) > 500_000_000:
            raise ValueError("Report archive exceeds the size limit")
        seen = set()
        for item in entries:
            path = PurePosixPath(item.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in item.filename
                or not path.parts
                or path.parts[0].startswith(".")
                or stat.S_ISLNK(item.external_attr >> 16)
                or path in seen
            ):
                raise ValueError("Unsafe report archive entry")
            seen.add(path)
        destination.mkdir(parents=True, exist_ok=True)
        for item in entries:
            target = destination / item.filename
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(item))


def download(run_id: int, name: str, destination: Path, *, not_before: str | None = None) -> bool:
    artifacts = pages(f"repos/{REPOSITORY}/actions/runs/{int(run_id)}/artifacts", "artifacts")
    matches = [
        item
        for item in artifacts
        if item["name"] == name
        and not item["expired"]
        and (not_before is None or item["created_at"] >= not_before)
    ]
    if not matches:
        return False
    artifact = max(matches, key=lambda item: item["id"])
    data = subprocess.run(
        ["gh", "api", f"repos/{REPOSITORY}/actions/artifacts/{int(artifact['id'])}/zip"],
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    extract(data, destination)
    return True


def attempt_started(run):
    attempt = api(
        f"repos/{REPOSITORY}/actions/runs/{int(run['id'])}/attempts/{int(run['run_attempt'])}"
    )
    return attempt["run_started_at"]


def current_pr(run):
    """Only a current open PR head can receive a new summary or preview."""
    candidates = run.get("pull_requests", [])
    if not candidates:
        sha = run["head_sha"]
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("Invalid run SHA")
        candidates = pages(f"repos/{REPOSITORY}/commits/{sha}/pulls")
    for candidate in candidates:
        pr = api(f"repos/{REPOSITORY}/pulls/{int(candidate['number'])}")
        if pr["state"] == "open" and pr["head"]["sha"] == run["head_sha"]:
            return pr
    return None


def run_url(run_id):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", REPOSITORY):
        raise ValueError("Invalid repository")
    return f"https://github.com/{REPOSITORY}/actions/runs/{int(run_id)}"
