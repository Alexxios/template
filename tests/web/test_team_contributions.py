"""Exercise contribution tracking on rendered projects with a paginated GitHub API."""

import json
import subprocess

import pytest
from jinja2 import Environment, FileSystemLoader

from .test_web import project as project
from .test_web import run_just, workflow

REPOSITORY = "example/workspace"
PREFIX = f"https://github.com/{REPOSITORY}/pull/"


@pytest.fixture
def tracker(project, monkeypatch):
    from .test_features import load_script

    return load_script(project, "codegen/render", monkeypatch)


def participant(account="Alice", own="`services/auth/`, `tests/auth/`", manual="—"):
    return f"| Name | @{account} | {own} | Authentication | old final | old auto | {manual} |\n"


def populate(project, *rows):
    members = []
    for row in rows:
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        members.append(
            {
                "name": cells[0],
                "account": cells[1].lstrip("@"),
                "paths": cells[2],
                "responsibilities": cells[3],
                "manual": cells[6],
            }
        )
    template = project / "templates/team/TEAM.md.jinja"
    template.write_text(
        template.read_text().replace(
            "{% set team = [] %}", "{% set team = " + repr(members) + " %}"
        )
    )
    environment = Environment(
        loader=FileSystemLoader(template.parent),
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    rendered = environment.get_template(template.name).render(contributions={})
    (project / "TEAM.md").write_text(rendered)
    return rendered


def pull(number, *files, author="alice", merged=True, base="main", previous=None):
    return {
        "number": number,
        "user": {"login": author} if author is not None else None,
        "merged_at": "2026-01-01T10:00:00Z" if merged else None,
        "changed_files": len(files),
        "base": {"ref": base},
        "files": [
            {"filename": file, **({"previous_filename": previous} if previous else {})}
            for file in files
        ],
    }


def github_api(monkeypatch, tracker, pulls):
    """Use the real CLI adapter; simulate gh --paginate --slurp returning two pages."""
    calls = []

    def run(command, **kwargs):
        assert command[:4] == ["gh", "api", "--hostname", "github.com"]
        assert kwargs == {"check": True, "capture_output": True, "text": True}
        endpoint = command[4].removeprefix(f"repos/{REPOSITORY}/")
        calls.append(endpoint)
        if endpoint.startswith("pulls?"):
            assert "base=" not in endpoint
            data = list(pulls.values())
        else:
            number = int(endpoint.split("/")[1])
            data = pulls[number]["files"] if "/files?" in endpoint else pulls[number]
        if isinstance(data, list):
            assert command[-2:] == ["--paginate", "--slurp"]
            data = [data[:1], data[1:]]
        else:
            assert len(command) == 5
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(data))

    monkeypatch.setattr(tracker.subprocess, "run", run)
    return calls


def row_cells(tracker, text, row=0):
    rows = [line for line in text.splitlines() if line.startswith("|")]
    return [cell.strip() for cell in rows[row + 2].strip("|").split("|")]


def test_union_filters_own_and_trivial_work_but_keeps_all_substantive_prs(
    project, tracker, monkeypatch
):
    manual = (
        f"[Help with orders]({PREFIX}3)<br>"
        f"[Own work]({PREFIX}1)<br>"
        "[Schema review](https://github.com/example/workspace/issues/22) — `libs/storage/`<br>"
        "[Own design](https://github.com/example/workspace/issues/23) — `services/auth/`<br>"
        "[Table edit](https://github.com/example/workspace/issues/24) — `TEAM.md`"
    )
    original = populate(project, participant(manual=manual), participant("bob", "`libs/common/`"))
    pulls = {
        1: pull(1, "services/auth/main.py", "tests/auth/test_main.py"),
        2: pull(2, "TEAM.md", "TEAMS.md"),
        3: pull(3, "services/auth/main.py", "services/orders/main.py", "TEAM.md"),
        4: pull(4, "docs/architecture.md", base="release"),
        5: pull(5, "infra/ci.yml", merged=False),
        6: pull(6, "libs/common/test.py", author="bob"),
        7: pull(7, "services/auth_extra/main.py", author="ALICE"),
        8: pull(8, "infra/deploy.yml", author="github-actions[bot]"),
        9: pull(9, "infra/deploy.yml", author=None),
    }
    calls = github_api(monkeypatch, tracker, pulls)
    assert tracker.sync(project, REPOSITORY)
    updated = (project / "TEAM.md").read_text()
    alice = row_cells(tracker, updated)
    assert alice[6] == manual
    assert alice[:4] == row_cells(tracker, original)[:4]
    assert alice[4] == (
        f"[Help with orders]({PREFIX}3)<br>[PR #4]({PREFIX}4)<br>[PR #7]({PREFIX}7)<br>"
        "[Schema review](https://github.com/example/workspace/issues/22)"
    )
    assert alice[5] == "<br>".join(f"[PR #{number}]({PREFIX}{number})" for number in [1, 3, 4, 7])
    assert row_cells(tracker, updated, 1)[4:6] == ["—", f"[PR #6]({PREFIX}6)"]
    assert calls.count("pulls/3/files?per_page=100") == 1
    assert not any("pulls/5/" in call or "pulls/8/" in call for call in calls)
    assert original.split("\n|", 1)[0] == updated.split("\n|", 1)[0]
    assert not tracker.sync(project, REPOSITORY), "Repeated runs must be idempotent"


def test_manual_coauthor_and_renames_keep_cross_subsystem_evidence(project, tracker, monkeypatch):
    populate(project, participant(manual=f"[Pair work]({PREFIX}2)"))
    github_api(
        monkeypatch,
        tracker,
        {
            1: pull(1, "services/auth/moved.py", previous="libs/other/old.py"),
            2: pull(2, "infra/docker-compose.yml", author="bob"),
        },
    )
    updated = tracker.render_team(
        project,
        tracker.collect(tracker.team_members(project), tracker.GitHub(REPOSITORY), ["TEAM.md"]),
    )
    cells = row_cells(tracker, updated)
    assert cells[4] == f"[PR #1]({PREFIX}1)<br>[Pair work]({PREFIX}2)"
    assert cells[5] == f"[PR #1]({PREFIX}1)"


def test_check_mode_does_not_write_and_changed_ownership_recalculates_history(
    project, tracker, monkeypatch
):
    original = populate(project, participant())
    github_api(monkeypatch, tracker, {1: pull(1, "libs/common/helpers.py")})
    assert tracker.sync(project, REPOSITORY, check=True)
    assert (project / "TEAM.md").read_text() == original
    assert tracker.sync(project, REPOSITORY)
    target = project / "TEAM.md"
    template = project / "templates/team/TEAM.md.jinja"
    template.write_text(
        template.read_text().replace("`tests/auth/`", "`tests/auth/`, `libs/common/`")
    )
    assert tracker.sync(project, REPOSITORY)
    assert row_cells(tracker, target.read_text())[4:6] == ["—", f"[PR #1]({PREFIX}1)"]


@pytest.mark.parametrize("failure", ["api", "truncated", "unmerged", "manual_paths"])
def test_failed_sync_never_writes_partial_results(project, tracker, monkeypatch, failure):
    manual = f"[Help]({PREFIX}2)" if failure == "unmerged" else "—"
    if failure == "manual_paths":
        manual = "[Review](https://github.com/example/workspace/issues/1)"
    original = populate(project, participant(manual=manual))
    pulls = {1: pull(1, "libs/common/file.py"), 2: pull(2, "infra/x", merged=False)}
    if failure == "truncated":
        pulls[1]["changed_files"] = 3001
    github_api(monkeypatch, tracker, pulls)
    if failure == "api":

        def fail(*args, **kwargs):
            raise subprocess.CalledProcessError(1, ["gh", "api"])

        monkeypatch.setattr(tracker.subprocess, "run", fail)
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        tracker.sync(project, REPOSITORY)
    assert (project / "TEAM.md").read_text() == original
    assert not list(project.glob(".codegen-*"))


@pytest.mark.parametrize(
    "entry", ["`../escape/`", "`/absolute`", "`services/*`", "services/auth/", "`a//b/`"]
)
def test_invalid_ownership_is_rejected_before_network(project, tracker, monkeypatch, entry):
    original = populate(project, participant(own=entry))
    calls = github_api(monkeypatch, tracker, {})
    with pytest.raises(ValueError):
        tracker.sync(project, REPOSITORY)
    assert not calls
    assert (project / "TEAM.md").read_text() == original


def test_duplicate_accounts_are_not_double_counted(project, tracker):
    populate(project, participant("Alice"), participant("alice"))
    with pytest.raises(ValueError, match="Duplicate"):
        tracker.team_members(project)


def test_configured_ignored_paths_do_not_suppress_mixed_work(project, tracker, monkeypatch):
    populate(project, participant())
    config = project / "pyproject.toml"
    config.write_text(
        config.read_text().replace(
            '["TEAM.md", "TEAMS.md", "templates/team/"]', '["TEAM.md", "generated/"]'
        )
    )
    github_api(
        monkeypatch,
        tracker,
        {
            1: pull(1, "generated/report.json"),
            2: pull(2, "generated/report.json", "infra/deploy.yml"),
        },
    )
    assert tracker.sync(project, REPOSITORY)
    assert row_cells(tracker, (project / "TEAM.md").read_text())[4:6] == [f"[PR #2]({PREFIX}2)"] * 2


def test_offline_validation_and_cli_failure_leave_file_intact(project):
    result = run_just(project, "check-team")
    assert result.returncode == 0, result.stderr
    original = populate(project, participant(own="not a path"))
    result = run_just(project, "check-team")
    assert result.returncode != 0
    assert "Expected comma-separated paths" in result.stderr
    assert (project / "TEAM.md").read_text() == original


def test_empty_table_does_not_fetch_or_invent_people(project, tracker, monkeypatch):
    calls = github_api(monkeypatch, tracker, {})
    assert not tracker.sync(project, REPOSITORY)
    assert calls == []


def test_contribution_collection_does_not_depend_on_markdown_layout(project, tracker, monkeypatch):
    populate(project, participant())
    template = project / "templates/team/TEAM.md.jinja"
    template.write_text(
        template.read_text().split("# Команда", 1)[0]
        + "{% for member in team %}\n"
        + "{{ member.name }}: {{ contributions.get(member.account | lower, {}).get('automatic', '—') }}\n"
        + "{% endfor %}\n"
    )
    github_api(monkeypatch, tracker, {1: pull(1, "libs/common/helpers.py")})
    assert tracker.sync(project, REPOSITORY)
    assert f"Name: [PR #1]({PREFIX}1)" in (project / "TEAM.md").read_text()


def test_local_codegen_preserves_team_without_fetching_or_storing_data(
    project, tracker, monkeypatch
):
    populate(project, participant())
    with monkeypatch.context() as patch:
        github_api(patch, tracker, {1: pull(1, "libs/common/helpers.py")})
        assert tracker.sync(project, REPOSITORY)
    template = project / "templates/team/TEAM.md.jinja"
    source = template.read_bytes()
    target = project / "TEAM.md"
    expected = target.read_bytes()
    assert b"<!-- team:" not in expected
    assert b"<!-- team:" not in source
    assert not (project / "scripts/codegen/team.py").exists()
    assert not list(template.parent.glob("*.json"))
    with monkeypatch.context() as patch:
        calls = github_api(patch, tracker, {})
        assert not tracker.sync(project)
        assert calls == []
    (project / "README.md").write_text("Outdated README\n")
    result = run_just(project, "codegen")
    assert result.returncode == 0, result.stderr
    assert (project / "README.md").read_text() != "Outdated README\n"
    assert target.read_bytes() == expected
    assert template.read_bytes() == source
    assert run_just(project, "check-generated").returncode == 0


def test_team_regeneration_fetches_current_data_without_a_snapshot(project, tracker, monkeypatch):
    populate(project, participant())
    pulls = {1: pull(1, "libs/common/first.py")}
    github_api(monkeypatch, tracker, pulls)
    assert tracker.sync(project, REPOSITORY)
    target = project / "TEAM.md"
    target.unlink()
    pulls[2] = pull(2, "libs/common/second.py")
    assert tracker.sync(project, REPOSITORY)
    assert row_cells(tracker, target.read_text())[5] == f"[PR #1]({PREFIX}1)<br>[PR #2]({PREFIX}2)"
    assert not list((project / "templates/team").glob("*.json"))


def test_missing_populated_team_requires_repository_before_writing(project):
    populate(project, participant())
    (project / "TEAM.md").unlink()
    readme = project / "README.md"
    readme.write_text("Keep this until generation can finish\n")
    result = run_just(project, "codegen")
    assert result.returncode == 1
    assert "requires --repository OWNER/REPO" in result.stderr
    assert readme.read_text() == "Keep this until generation can finish\n"
    assert not (project / "TEAM.md").exists()


def test_team_render_error_does_not_replace_documents(project, tracker, monkeypatch):
    from jinja2 import TemplateError

    populate(project, participant())
    paths = [project / "TEAM.md", project / "README.md"]
    before = {path: path.read_bytes() for path in paths}
    template = project / "templates/team/TEAM.md.jinja"
    template.write_text(template.read_text() + "{% if contributions %}{{ missing }}{% endif %}")
    github_api(monkeypatch, tracker, {1: pull(1, "libs/common/helpers.py")})
    with pytest.raises(TemplateError):
        tracker.sync(project, REPOSITORY)
    assert all(path.read_bytes() == text for path, text in before.items())


def test_workflow_uses_trusted_branch_and_reviewed_pr_with_only_team_changes(project):
    config = workflow(project, "team-contributions")
    assert config["on"]["pull_request_target"]["types"] == ["closed"]
    assert "schedule" in config["on"] and "workflow_dispatch" in config["on"]
    job = config["jobs"]["update"]
    assert "merged == true" in job["if"]
    checkout = job["steps"][0]
    assert checkout["with"]["ref"] == "${{ github.event.repository.default_branch }}"
    assert checkout["with"]["persist-credentials"] == "false"
    pr = job["steps"][-1]["with"]
    assert pr["add-paths"] == "TEAM.md"
    assert pr["branch"] == "docs/team-contributions-${{ github.run_id }}-${{ github.run_attempt }}"
    assert pr["author"] == pr["committer"]
    assert pr["author"].startswith("github-actions[bot]")
    assert job["steps"][-1]["if"] == "${{ steps.pending.outputs.exists != 'true' }}"
    assert "REPOSITORY_MAINTENANCE_ISSUE" in pr["body"]
    assert pr["commit-message"].startswith("docs:")
    assert (
        "pull_request.head"
        not in (project / ".github/workflows/team-contributions.yml").read_text()
    )


def test_required_gate_rejects_failed_cancelled_and_skipped_checks(project):
    gate = workflow(project, "pull-request")["jobs"]["required"]
    assert gate["name"] == "Repository checks"
    assert gate["needs"] == "checks"
    assert gate["if"] == "${{ always() }}"
    step = gate["steps"][0]
    assert step["env"]["RESULT"] == "${{ needs.checks.result }}"
    for result in ("success", "failure", "cancelled", "skipped"):
        completed = subprocess.run(["bash", "-c", step["run"]], env={"RESULT": result})
        assert (completed.returncode == 0) == (result == "success")


def test_governance_docs_render_and_generated_readme_keeps_their_links(project):
    for name in (
        "TEAM.md",
        "CONTRIBUTING.md",
        "AGENTS.md",
        ".env.example",
        ".gitignore",
        ".github/ISSUE_TEMPLATE/task.yml",
        ".github/pull_request_template.md",
        "docs/repository-setup.md",
        "docs/repository-workflow.md",
        "docs/team-contributions.md",
        "docs/architecture.md",
        "docs/data-model.md",
        "docs/api.md",
        "docs/migrations.md",
        "docs/ai-usage.md",
    ):
        assert (project / name).is_file()
    before = (project / "README.md").read_text()
    assert "TEAM.md" in before and "AGENTS.md" in before and "docs/migrations.md" in before
    assert run_just(project, "codegen").returncode == 0
    assert (project / "README.md").read_text() == before
    result = run_just(project, "docs")
    assert result.returncode == 0, result.stdout + result.stderr
