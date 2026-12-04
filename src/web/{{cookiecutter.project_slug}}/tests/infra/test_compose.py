"""Validate the Compose examples without starting containers."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMBINATIONS = [
    ["docker-compose.yml"],
    ["docker-compose.yml", "docker-compose.dev.yml"],
]
if (ROOT / "infra/docker-compose.https.yml").exists():
    COMBINATIONS.append(
        ["docker-compose.yml", "docker-compose.dev.yml", "docker-compose.https.yml"]
    )


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker Compose CLI is not installed")
@pytest.mark.parametrize("files", COMBINATIONS, ids=lambda files: "+".join(files))
def test_compose_configuration(files):
    command = ["docker", "compose", "--env-file", ".env.example"]
    for name in files:
        command.extend(["-f", f"infra/{name}"])
    result = subprocess.run(
        [*command, "config", "--quiet"], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
