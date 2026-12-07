"""Exercise opt-in stacks and boundaries around privileged report consumption."""

import importlib.util
import io
import json
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from cookiecutter.main import cookiecutter

from .test_web import ROOT, run_just, workflow
from .test_web import project as project


@pytest.mark.parametrize("https", ["no", "yes"])
@pytest.mark.parametrize("previews", ["no", "yes"])
def test_option_combinations(tmp_path, cookiecutter_config, https, previews):
    context = {"https": https, "pr_previews": previews}
    root = Path(
        cookiecutter(
            str(ROOT),
            directory="src/web",
            no_input=True,
            output_dir=str(tmp_path),
            extra_context=context,
        )
    )
    assert list((root / "services").iterdir()) == [root / "services/.gitkeep"]
    options = json.loads((ROOT / "src/web/cookiecutter.json").read_text())
    assert "starter" not in options and "starter_name" not in options
    assert (root / "infra/docker-compose.https.yml").exists() == (https == "yes")
    assert (root / ".github/workflows/publish-previews.yml").exists() == (previews == "yes")
    assert not (root / ".github/workflows/report-summary.yml").exists()
    if shutil.which("docker"):
        result = run_just(root, "test", "monorepo")
        assert result.returncode == 0, result.stderr
        if https == "yes":
            compose = subprocess.run(
                [
                    "docker",
                    "compose",
                    "--env-file",
                    ".env.example",
                    "-f",
                    "infra/docker-compose.yml",
                    "-f",
                    "infra/docker-compose.dev.yml",
                    "-f",
                    "infra/docker-compose.https.yml",
                    "config",
                    "--format",
                    "json",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                check=True,
            )
            services = json.loads(compose.stdout)["services"]
            assert all(
                not service.get("ports") for name, service in services.items() if name != "nginx"
            )
    if previews == "yes":
        assert "deploy" not in workflow(root, "ci")["jobs"]
        publish = workflow(root, "publish-previews")
        assert publish["concurrency"]["queue"] == "max"
        assert publish["permissions"]["contents"] == "read"
        assert (
            publish["jobs"]["publish"]["steps"][0]["with"]["ref"]
            == "${{ github.event.repository.default_branch }}"
        )
        assert (
            "default-site-published"
            in (root / ".github/workflows/bootstrap-badges.yml").read_text()
        )
        assert publish["on"]["workflow_call"]["inputs"]["run-id"]["required"] == "true"
        assert publish["on"]["workflow_run"]["workflows"] == [
            "Default branch checks and Pages deployment"
        ]
        pr = workflow(root, "pull-request")
        assert pr["jobs"]["publish"]["uses"] == "./.github/workflows/publish-previews.yml"
        linked = pr["jobs"]["summary"]
        assert linked["needs"] == ["checks", "publish"]
        assert "!cancelled()" in linked["if"]
        action = linked["steps"][-1]
        assert action["uses"] == "allure-framework/allure-action@v0.9.0"
        assert "needs.publish.result == 'success'" in action["with"]["remote-href"]
        assert "needs.publish.outputs.preview-url" in action["with"]["remote-href"]
        assert linked["permissions"]["checks"] == "write"


def load_script(project, name, monkeypatch):
    aliases = {
        "report_artifacts": "reports/artifacts",
        "report_summary": "reports/summary",
        "publish_previews": "reports/publish",
    }
    name = aliases.get(name, name)
    monkeypatch.syspath_prepend(str(project))
    for key in list(sys.modules):
        if key == "scripts" or key.startswith("scripts."):
            monkeypatch.delitem(sys.modules, key)
    spec = importlib.util.spec_from_file_location(
        name.replace("/", "_"), project / f"scripts/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec.loader.exec_module(module)
    return module


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as output:
        for name, content in entries:
            output.writestr(name, content)
    return stream.getvalue()


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", "nested/../../escape", "nested\\escape", ".git/config"]
)
def test_artifact_reader_rejects_unsafe_paths(project, tmp_path, monkeypatch, name):
    module = load_script(project, "report_artifacts", monkeypatch)
    target = tmp_path / "extracted"
    with pytest.raises(ValueError):
        module.extract(archive([("safe.txt", "safe"), (name, "bad")]), target)
    assert not target.exists()


def test_artifact_reader_rejects_links_and_accepts_reports(project, tmp_path, monkeypatch):
    module = load_script(project, "report_artifacts", monkeypatch)
    entry = zipfile.ZipInfo("link")
    entry.create_system = 3
    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError):
        module.extract(archive([(entry, "outside")]), tmp_path / "bad")
    module.extract(archive([("services/api/index.html", "<p>report</p>")]), tmp_path / "good")
    assert (tmp_path / "good/services/api/index.html").read_text() == "<p>report</p>"


def test_summary_retains_failures_without_rendering_artifact_markup(project, monkeypatch):
    module = load_script(project, "report_summary", monkeypatch)
    report = project / "reports/services/api/summary.json"
    report.parent.mkdir(parents=True)
    report.write_text(
        json.dumps(
            {
                "badges": {
                    "tests": {"message": "3 failed"},
                    "lint": {"message": "[click](https://bad) @everyone"},
                }
            }
        )
    )
    summary = module.summarize(project / "reports")
    assert "3 failed" in summary
    assert "[click]" not in summary
    assert "@everyone" not in summary


def test_preview_retention_closes_expires_and_caps(tmp_path, monkeypatch):
    # This script has no Cookiecutter substitutions; load its source directly.
    source = ROOT / "src/web/{{cookiecutter.project_slug}}"
    module = load_script(source, "publish_previews", monkeypatch)
    now = 2_000_000
    for number in range(1, 25):
        directory = tmp_path / "pr" / str(number)
        directory.mkdir(parents=True)
        created = 0 if number == 1 else now - number
        (directory / "preview.json").write_text(json.dumps({"created": created}))
    module.prune(tmp_path, set(range(1, 24)), now)
    remaining = {int(path.name) for path in (tmp_path / "pr").iterdir()}
    assert remaining == set(range(2, 22))


@pytest.mark.parametrize("event_kind", ["push", "pull_request", "call", "fork", "missing_reports"])
def test_preview_assembly_preserves_default_and_only_publishes_current_local_pr(
    tmp_path, monkeypatch, event_kind
):
    source = ROOT / "src/web/{{cookiecutter.project_slug}}"
    module = load_script(source, "publish_previews", monkeypatch)
    monkeypatch.setattr(module, "REPOSITORY", "owner/repo")
    site = tmp_path / "site"
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    run = {
        "id": 2,
        "run_attempt": 3,
        "head_sha": "a" * 40,
        "event": "push" if event_kind == "push" else "pull_request",
        "head_branch": "main",
        "head_repository": {"full_name": "other/fork" if event_kind == "fork" else "owner/repo"},
    }
    calls = []

    def api(path):
        return run if "/runs/" in path else {"default_branch": "main"}

    def pages(path, key=None):
        if not key:
            return [{"number": 7}]
        assert path.endswith("/actions/artifacts?name=hosted-site")
        return [
            {
                "id": number,
                "expired": number == 2,
                "workflow_run": {
                    "id": number,
                    "repository_id": 1,
                    "head_repository_id": 3 if number == 3 else 1,
                },
            }
            for number in (1, 2, 3)
        ]

    def download(run_id, name, destination, **kwargs):
        calls.append((run_id, name))
        if run_id == 1:
            (destination / "reports").mkdir(parents=True)
            (destination / "index.html").write_text("old docs")
            (destination / "reports/index.html").write_text("old default reports")
            preview = destination / "pr/7"
            preview.mkdir(parents=True)
            (preview / "index.html").write_text("old preview")
            (preview / "preview.json").write_text(
                json.dumps({"created": module.time.time(), "sha": "b" * 40})
            )
            return True
        if event_kind == "missing_reports":
            return False
        destination.mkdir(parents=True)
        (destination / "index.html").write_text(
            "new docs" if name == "site-bundle" else "new preview"
        )
        return True

    monkeypatch.setattr(module, "api", api)
    monkeypatch.setattr(module, "attempt_started", lambda run: "2026-12-04T00:00:00Z")
    monkeypatch.setattr(module, "pages", pages)
    monkeypatch.setattr(module, "download", download)
    monkeypatch.setattr(
        module,
        "current_pr",
        lambda run: {"number": 7, "head": {"repo": {"full_name": "owner/repo"}}},
    )
    if event_kind == "call":
        monkeypatch.setenv("CHECK_RUN_ID", "2")
        module.prepare(site, {"pull_request": {"number": 7}})
    else:
        module.prepare(site, {"workflow_run": {"id": 2}})
    assert (site / "index.html").read_text() == ("new docs" if event_kind == "push" else "old docs")
    assert (site / "pr/7/index.html").read_text() == (
        "new preview" if event_kind in ("pull_request", "call") else "old preview"
    )
    assert ("preview=pr/7/" in output.read_text()) == (event_kind in ("pull_request", "call"))
    if event_kind == "fork":
        assert calls == [(1, "hosted-site")]


@pytest.mark.parametrize("profile,examples", [("local", 50), ("ci", 100), ("fuzz", 1000)])
def test_hypothesis_profile_is_loaded_by_shared_hooks(project, profile, examples):
    import os
    import sys

    result = subprocess.run(
        [
            str(Path(sys.prefix) / "bin/uv"),
            "run",
            "--project",
            str(ROOT),
            "--no-sync",
            "python",
            "-c",
            "import runpy; runpy.run_path('conftest.py'); from hypothesis import settings; print(settings.default.max_examples)",
        ],
        cwd=project,
        env={**os.environ, "HYPOTHESIS_PROFILE": profile},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == str(examples)


def test_previous_attempt_artifacts_cannot_be_presented_as_current_reports(
    project, tmp_path, monkeypatch
):
    from types import SimpleNamespace

    module = load_script(project, "report_artifacts", monkeypatch)
    artifacts = [
        {"name": "check-reports", "expired": False, "created_at": "2026-12-03T00:00:00Z", "id": 1}
    ]
    monkeypatch.setattr(module, "pages", lambda *args: artifacts)
    calls = []

    def fetch(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=archive([("index.html", "current report")]))

    monkeypatch.setattr(module.subprocess, "run", fetch)
    assert not module.download(
        123, "check-reports", tmp_path / "old", not_before="2026-12-04T00:00:00Z"
    )
    assert not calls
    artifacts[0]["created_at"] = "2026-12-04T00:00:01Z"
    assert module.download(
        123, "check-reports", tmp_path / "current", not_before="2026-12-04T00:00:00Z"
    )
    assert (tmp_path / "current/index.html").read_text() == "current report"
