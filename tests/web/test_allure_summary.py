"""Exercise the inputs supplied to the official Allure action."""

import json
import subprocess

from .test_web import project as project
from .test_web import workflow


def test_summary_collects_native_allure_directories_without_workspace_summaries(project):
    summary = workflow(project, "pull-request")["jobs"]["summary"]
    collect = next(
        step for step in summary["steps"] if step.get("name") == "Collect Allure reports"
    )
    scopes = ("monorepo", "services/api", "libs/common")
    for scope in scopes:
        directory = project / "incoming" / scope
        (directory / "allure").mkdir(parents=True)
        (directory / "summary.json").write_text('{"badges": {}}')
        (directory / "allure/summary.json").write_text(
            json.dumps({"name": scope, "stats": {"total": 0}})
        )
        (directory / "allure/index.html").write_text("<html>Allure report</html>")
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", collect["run"]],
        cwd=project,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    target = project / "allure-reports"
    assert {path.relative_to(target).as_posix() for path in target.rglob("summary.json")} == {
        f"{scope}/allure/summary.json" for scope in scopes
    }
    for scope in scopes:
        assert (target / scope / "allure/index.html").is_file()
        assert (project / "incoming" / scope / "summary.json").is_file()


def test_pr_uses_original_allure_action_after_reports_are_ready(project):
    pr = workflow(project, "pull-request")
    assert set(pr["on"]) == {"pull_request"}
    assert pr["concurrency"]["queue"] == "max"
    assert "github.event.pull_request.number" in pr["concurrency"]["group"]
    summary = pr["jobs"]["summary"]
    assert summary["needs"] == "checks"
    assert "!cancelled()" in summary["if"]
    assert "needs.checks.outputs.reports-ready == 'true'" in summary["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in summary["if"]
    assert "github.actor != 'dependabot[bot]'" in summary["if"]
    assert summary["permissions"]["pull-requests"] == summary["permissions"]["checks"] == "write"
    assert summary["steps"][-1]["uses"] == "allure-framework/allure-action@v0.9.0"
    assert summary["steps"][-1]["with"] == {
        "report-directory": "allure-reports/",
        "github-token": "${{ github.token }}",
    }
    assert all("checkout" not in step.get("uses", "") for step in summary["steps"])
    checks = workflow(project, "checks")
    assert (
        checks["on"]["workflow_call"]["outputs"]["reports-ready"]["value"]
        == "${{ jobs.reports.outputs.reports-ready }}"
    )
    reports = checks["jobs"]["reports"]
    assert "steps.allure.outcome == 'success'" in reports["outputs"]["reports-ready"]
    assert "steps.artifact.outcome == 'success'" in reports["outputs"]["reports-ready"]
    build = next(step for step in reports["steps"] if step.get("id") == "allure")
    assert '--name "$member"' in build["run"]
    assert not (project / "scripts/reports/comment.py").exists()
    assert not (project / ".github/workflows/report-summary.yml").exists()
