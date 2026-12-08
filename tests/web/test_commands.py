"""Exercise justfile entry points using the repository's installed Python tools."""

import json
from pathlib import Path

import pytest

from .test_web import generate, run_just
from .test_web import project as project


@pytest.mark.parametrize("kind", ["service", "lib"])
def test_creation_requires_a_name_without_changing_the_workspace(project, kind):
    readme = (project / "README.md").read_bytes()
    result = run_just(project, f"new-{kind}")
    assert result.returncode != 0
    assert f"just new-{kind} name [description]" in result.stderr
    assert (project / "README.md").read_bytes() == readme


def test_lint_checks_code_and_formatting_and_propagates_failures(project):
    assert generate(project, "lib", "common").returncode == 0
    result = run_just(project, "lint")
    assert result.returncode == 0, result.stdout + result.stderr
    source = project / "libs/common/src/common/example.py"
    source.write_text("x=1\n")
    result = run_just(project, "lint")
    assert result.returncode != 0
    assert "unformatted" in result.stdout or "format" in result.stdout
    source.write_text("import os\n")
    result = run_just(project, "lint")
    assert result.returncode != 0
    assert "F401" in result.stdout
    result = run_just(project, "check", "libs/common")
    assert result.returncode != 0
    assert (project / "reports/libs/common/junit.xml").is_file()


def test_pytest_creates_standard_reports_and_propagates_failures(project):
    assert generate(project, "lib", "common").returncode == 0
    result = run_just(project, "test")
    assert result.returncode == 0, result.stdout + result.stderr
    for report in ("junit.xml", "coverage.xml", "coverage.json", "coverage/index.html"):
        assert (project / "reports/libs/common" / report).stat().st_size > 0
    (project / "libs/common/tests/test_smoke.py").write_text(
        "def test_failure():\n    assert False\n"
    )
    assert generate(project, "lib", "later").returncode == 0
    result = run_just(project, "test")
    assert result.returncode != 0
    assert "1 failed" in result.stdout
    assert (project / "reports/libs/later/test.exit").read_text() == "0\n"
    assert (project / "reports/monorepo/test.exit").read_text() == "0\n"


def test_positional_scope_only_checks_the_selected_member(project):
    for name in ("common", "broken"):
        assert generate(project, "lib", name).returncode == 0
    (project / "libs/broken/tests/test_smoke.py").write_text(
        'import os\n\nraise RuntimeError("Do not collect another member")\n'
    )
    # A directory matching the recipe name must not suppress the check.
    (project / "check").mkdir()
    result = run_just(project, "check", "libs/common")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert (project / "reports/libs/common/junit.xml").is_file()
    assert (project / "reports/libs/common/ruff.json").is_file()
    assert not (project / "reports/libs/broken").exists()
    assert not (project / "reports/monorepo").exists()


def test_format_scope_only_changes_selected_member(project):
    for name in ("common", "other"):
        assert generate(project, "lib", name).returncode == 0
        (project / f"libs/{name}/src/{name}/example.py").write_text("value=1\n")
    result = run_just(project, "format", "libs/common")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "libs/common/src/common/example.py").read_text() == "value = 1\n"
    assert (project / "libs/other/src/other/example.py").read_text() == "value=1\n"


def test_typecheck_finds_errors_and_check_propagates_them(project):
    assert generate(project, "lib", "common").returncode == 0
    result = run_just(project, "typecheck")
    assert result.returncode == 0, result.stdout + result.stderr
    (project / "libs/common/src/common/example.py").write_text(
        'def answer() -> int:\n    return "wrong type"\n'
    )
    result = run_just(project, "check", "libs/common")
    assert result.returncode != 0
    assert "invalid-explicit-return" in result.stdout + result.stderr
    assert (project / "reports/libs/common/lint.exit").read_text() == "0\n"
    assert (project / "reports/libs/common/test.exit").read_text() == "0\n"


def test_typecheck_limits_scope_and_continues_after_member_errors(project):
    for name in ("common", "broken"):
        assert generate(project, "lib", name).returncode == 0
    (project / "libs/broken/src/broken/example.py").write_text('value: int = "wrong"\n')
    (project / "scripts/reports/broken.py").write_text('value: int = "wrong"\n')
    result = run_just(project, "typecheck", "libs/common")
    assert result.returncode == 0, result.stdout + result.stderr
    result = run_just(project, "typecheck")
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "src/broken/example.py" in output
    assert "scripts/reports/broken.py" in output


def test_monorepo_lint_includes_scripts_in_reports_subdirectory(project):
    (project / "scripts/reports/broken.py").write_text("import os\n")
    result = run_just(project, "lint", "monorepo")
    assert result.returncode != 0
    assert "F401" in result.stdout and "scripts/reports/broken.py" in result.stdout


@pytest.fixture
def quality_scopes(project):
    paths = {
        "monorepo": [
            "root_task.py",
            "tools/task.py",
            "infra/task.py",
            "scripts/reports/task.py",
            "services/shared_task.py",
            "libs/shared_task.py",
        ]
    }
    for kind, group, name in (("service", "services", "api"), ("lib", "libs", "common")):
        result = generate(project, kind, name)
        assert result.returncode == 0, result.stdout + result.stderr
        scope = f"{group}/{name}"
        if kind == "service":
            # File selection does not need FastAPI in the collection's test environment.
            (project / scope / f"src/{name}/main.py").unlink()
            (project / scope / f"src/{name}/routers/health.py").unlink()
        paths[scope] = [
            f"{scope}/{relative}"
            for relative in (
                f"src/{name}/example.py",
                "tests/test_extra.py",
                "conftest.py",
                "root_task.py",
                "scripts/task.py",
                "migrations/env.py",
                "migrations/versions/initial.py",
                "example.pyi",
            )
        ]
    excluded = ["reports/snapshot.py", "security/semgrep/example.py"]
    for prefix in ("", "services/api/", "libs/common/"):
        excluded.extend(
            f"{prefix}{directory}/example.py"
            for directory in (
                "templates",
                "site",
                ".venv",
                ".venvs/local",
                ".tox/local",
                "tools/build",
                "dist",
            )
        )
    for relative in [p for files in paths.values() for p in files] + excluded:
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import os\n\nvalue=1\n")
    return paths, excluded


@pytest.mark.parametrize("scope", ["", "monorepo", "services/api", "libs/common"])
def test_lint_and_format_cover_the_same_code_and_preserve_exclusions(
    project, quality_scopes, scope
):
    paths, excluded = quality_scopes
    scopes = [scope] if scope else list(paths)
    result = run_just(project, "lint", scope)
    assert result.returncode != 0
    for selected in scopes:
        expected = {project / path for path in paths[selected]}
        for report in ("ruff.json", "ruff-format.json"):
            diagnostics = json.loads((project / "reports" / selected / report).read_text())
            assert {Path(item["filename"]).resolve() for item in diagnostics} == expected

    result = run_just(project, "format", scope)
    assert result.returncode == 0, result.stdout + result.stderr
    for selected, files in paths.items():
        expected = "import os\n\nvalue = 1\n" if selected in scopes else "import os\n\nvalue=1\n"
        for relative in files:
            assert (project / relative).read_text() == expected
    for relative in excluded:
        assert (project / relative).read_text() == "import os\n\nvalue=1\n"
    # lint's formatter must now accept exactly the files format changed.
    run_just(project, "lint", scope)
    for selected in scopes:
        assert (project / "reports" / selected / "format.exit").read_text() == "0\n"


@pytest.mark.parametrize("scope", ["", "monorepo", "services/api", "libs/common"])
def test_typecheck_covers_all_scope_code_and_preserves_exclusions(project, quality_scopes, scope):
    paths, excluded = quality_scopes
    for relative in [p for files in paths.values() for p in files] + excluded:
        (project / relative).write_text('value: int = "wrong"\n')
    scopes = [scope] if scope else list(paths)
    result = run_just(project, "typecheck", scope)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    for selected in scopes:
        for relative in paths[selected]:
            diagnostic_path = relative if selected == "monorepo" else relative[len(selected) + 1 :]
            assert diagnostic_path in output
            (project / relative).write_text("value: int = 1\n")
    # Errors in other scopes and excluded paths must not affect the selected scope.
    result = run_just(project, "typecheck", scope)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("recipe", ["test", "lint", "typecheck", "check", "format"])
@pytest.mark.parametrize("scope", ["libs/missing", "../outside", "integration"])
def test_unknown_scope_does_not_run_checks(project, recipe, scope):
    result = run_just(project, recipe, scope)
    assert result.returncode != 0
    assert f"Unknown scope: {scope}" in result.stderr
    assert not (project / "reports").exists()
