"""Render README.md locally and update TEAM.md from GitHub through Jinja templates."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

ROOT = Path(__file__).resolve().parents[2]
EMPTY = {"", "—", "-"}


def members(root: Path = ROOT) -> list[Path]:
    """Find member directories for README and report rendering."""
    paths = [
        path.parent
        for group in ("services", "libs")
        for path in sorted((root / group).glob("*/pyproject.toml"))
        if not path.parent.name.startswith(".")
    ]
    for path in paths:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", path.name):
            raise ValueError(f"Invalid member directory: {path.relative_to(root)}")
    return paths


def context(root: Path = ROOT) -> dict:
    config = tomllib.loads((root / "pyproject.toml").read_text())
    grouped = {"services": [], "libs": []}
    for member in members(root):
        grouped[member.parent.name].append(
            {"name": member.name, "path": member.relative_to(root).as_posix()}
        )
    return {
        "project": config["project"],
        **grouped,
    }


def environment(directory: Path) -> Environment:
    return Environment(
        loader=FileSystemLoader(directory),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def paths(cell: str) -> list[str]:
    """Accept explicit repository files or directory prefixes, without globs."""
    if cell.strip() in EMPTY:
        return []
    if not re.fullmatch(r"`[^`]+`(?:\s*,\s*`[^`]+`)*", cell.strip()):
        raise ValueError(f"Expected comma-separated paths in backticks: {cell}")
    result = re.findall(r"`([^`]+)`", cell)
    for path in result:
        if (
            path.startswith("/")
            or any(part in {"", ".", ".."} for part in path.rstrip("/").split("/"))
            or any(char in path for char in "\\*?[]|\r\n")
        ):
            raise ValueError(f"Use a repository-relative file or directory ending in /: {path}")
    return result


def matches(path: str, prefixes: list[str]) -> bool:
    return any(
        path.startswith(prefix) if prefix.endswith("/") else path == prefix for prefix in prefixes
    )


def manual_entries(cell: str) -> list[tuple[str, str, list[str]]]:
    """Each entry is a Markdown link, optionally followed by explicit paths."""
    if cell.strip() in EMPTY:
        return []
    result = []
    for entry in re.split(r"\s*<br\s*/?>\s*", cell, flags=re.IGNORECASE):
        match = re.fullmatch(
            r"(\[[^\[\]\n]+\]\((https://[^\s)]+)\))(?:\s+—\s+(.+))?", entry.strip()
        )
        if not match:
            raise ValueError(f"Invalid manual contribution: {entry}")
        link, url, scope = match.groups()
        parsed = urlsplit(url)
        if (
            not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(f"Use a canonical HTTPS evidence URL: {url}")
        explicit = paths(scope or "")
        if not explicit and not re.fullmatch(
            r"https://github\.com/[^/]+/[^/]+/pull/[1-9][0-9]*/?", url, re.IGNORECASE
        ):
            raise ValueError(f"Manual Issue/external evidence needs explicit paths: {url}")
        result.append((link, url.rstrip("/"), explicit))
    return result


def team_members(root: Path) -> list[dict]:
    template = environment(root / "templates/team").get_template("TEAM.md.jinja")
    team = getattr(template.make_module({"contributions": {}}), "team", None)
    if not isinstance(team, list):
        raise ValueError("The team template must define a list named team")
    accounts = set()
    fields = ("name", "account", "paths", "responsibilities", "manual")
    for member in team:
        if not isinstance(member, dict) or any(
            not isinstance(member.get(key), str) for key in fields
        ):
            raise ValueError(f"Each team member needs string fields: {', '.join(fields)}")
        if any(char in member[key] for key in fields for char in "|\r\n"):
            raise ValueError("Use one line per field and &#124; for a literal pipe")
        account = member["account"].lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", account):
            raise ValueError(f"Invalid GitHub account: {member['account']}")
        if account in accounts:
            raise ValueError(f"Duplicate GitHub account: {account}")
        accounts.add(account)
        if not member["name"].strip() or not member["responsibilities"].strip():
            raise ValueError(f"Fill in name and responsibilities for {account}")
        paths(member["paths"])
        manual_entries(member["manual"])
    return team


def ignored_paths(root: Path) -> list[str]:
    settings = tomllib.loads((root / "pyproject.toml").read_text())
    ignored = settings.get("tool", {}).get("team_contributions", {}).get("ignored_paths", [])
    if not isinstance(ignored, list) or any(
        not isinstance(path, str) or "`" in path for path in ignored
    ):
        raise ValueError("tool.team_contributions.ignored_paths must be a list of paths")
    paths(", ".join(f"`{path}`" for path in ignored))
    return ignored


class GitHub:
    def __init__(self, repository: str):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Repository must be OWNER/REPO")
        self.repository = repository
        self.prefix = f"https://github.com/{repository}/pull/"
        self.cache: dict[int, dict] = {}

    def api(self, endpoint: str, *, paginate: bool = False):
        command = ["gh", "api", "--hostname", "github.com", f"repos/{self.repository}/{endpoint}"]
        if paginate:
            command.extend(["--paginate", "--slurp"])
        data = json.loads(
            subprocess.run(command, check=True, capture_output=True, text=True).stdout
        )
        return [item for page in data for item in page] if paginate else data

    def pull(self, number: int) -> dict:
        if number not in self.cache:
            detail = self.api(f"pulls/{number}")
            if not detail["merged_at"]:
                raise ValueError(f"PR #{number} is not merged; register completed work only")
            files = self.api(f"pulls/{number}/files?per_page=100", paginate=True)
            # GitHub caps this endpoint at 3000 files. Never silently filter partial data.
            if len(files) != detail["changed_files"]:
                raise ValueError(f"Incomplete file list for PR #{number}; TEAM.md was not updated")
            self.cache[number] = {
                "number": number,
                "url": f"{self.prefix}{number}",
                "paths": sorted(
                    {
                        path
                        for file in files
                        for path in (file["filename"], file.get("previous_filename"))
                        if path
                    }
                ),
            }
        return self.cache[number]

    def merged(self, accounts: set[str]) -> dict[str, list[dict]]:
        result: dict[str, list[dict]] = {account: [] for account in accounts}
        # List, rather than Search, avoids Search's 1000-result cap. Include all base branches.
        query = urlencode(
            {"state": "closed", "sort": "created", "direction": "asc", "per_page": 100}
        )
        for pull in self.api(f"pulls?{query}", paginate=True):
            user = pull.get("user") or {}
            author = user.get("login", "").lower()
            if pull["merged_at"] and author in accounts:
                result[author].append(self.pull(pull["number"]))
        return result

    def manual_paths(self, url: str, explicit: list[str]) -> list[str]:
        match = re.fullmatch(re.escape(self.prefix) + r"([1-9][0-9]*)", url, re.IGNORECASE)
        if match:
            # Actual PR files are authoritative even if a manual entry supplied paths.
            return self.pull(int(match[1]))["paths"]
        if not explicit:
            raise ValueError(f"Manual Issue/external evidence needs explicit paths: {url}")
        return explicit


def collect(team: list[dict], github: GitHub, ignored: list[str]) -> dict:
    if not team:
        return {}
    pulls = github.merged({member["account"].lower() for member in team})
    result = {}
    for member in team:
        own = paths(member["paths"])
        account = member["account"].lower()
        automatic = []
        combined = {}
        for pull in sorted(pulls[account], key=lambda item: item["number"]):
            relevant = [path for path in pull["paths"] if not matches(path, ignored)]
            if not relevant:
                continue
            link = f"[PR #{pull['number']}]({pull['url']})"
            automatic.append(link)
            if any(not matches(path, own) for path in relevant):
                combined[pull["url"].lower()] = link
        for link, url, explicit in manual_entries(member["manual"]):
            relevant = [
                path for path in github.manual_paths(url, explicit) if not matches(path, ignored)
            ]
            if any(not matches(path, own) for path in relevant):
                # Prefer the participant's description when the same PR occurs in both columns.
                combined[url.lower()] = link
        result[account] = {
            "additional": "<br>".join(combined.values()) or "—",
            "automatic": "<br>".join(automatic) or "—",
        }
    return result


def render_team(root: Path, contributions: dict) -> str:
    return (
        environment(root / "templates/team")
        .get_template("TEAM.md.jinja")
        .render(contributions=contributions)
    )


def sync(root: Path = ROOT, repository: str | None = None, *, check: bool = False) -> list[Path]:
    team = team_members(root)
    ignored = ignored_paths(root)
    rendered = {
        root / "README.md": environment(root / "templates/readme")
        .get_template("README.md.jinja")
        .render(**context(root)),
    }
    if repository is not None:
        rendered[root / "TEAM.md"] = render_team(root, collect(team, GitHub(repository), ignored))
    elif not team:
        rendered[root / "TEAM.md"] = render_team(root, {})
    elif not (root / "TEAM.md").exists():
        raise ValueError("Generating TEAM.md with participants requires --repository OWNER/REPO")
    # Keep an existing populated TEAM.md intact during offline README generation.
    changed = [
        path for path, text in rendered.items() if not path.exists() or path.read_text() != text
    ]
    if not check:
        # Render both documents before replacing any existing output.
        with tempfile.TemporaryDirectory(prefix=".codegen-", dir=root) as directory:
            for path in changed:
                temporary = Path(directory) / path.name
                temporary.write_text(rendered[path])
                temporary.replace(path)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository", help="Generate TEAM.md using current GitHub OWNER/REPO data"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check README; also check TEAM when --repository is given",
    )
    mode.add_argument(
        "--validate-team", action="store_true", help="Validate the team template offline"
    )
    args = parser.parse_args()
    try:
        if args.validate_team:
            team_members(ROOT)
            ignored_paths(ROOT)
            return
        changed = sync(repository=args.repository, check=args.check)
    except (ValueError, OSError, KeyError, TemplateError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    for path in changed:
        print(f"{'Out of date' if args.check else 'Generated'}: {path.relative_to(ROOT)}")
    if args.check and changed:
        command = f"just team-sync {args.repository}" if args.repository else "just codegen"
        parser.exit(1, f"Run {command} and commit the generated documents.\n")


if __name__ == "__main__":
    main()
