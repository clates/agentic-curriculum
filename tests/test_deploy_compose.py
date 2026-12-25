"""App-only deployment contract for the independently managed HTTPS proxy."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

COMPOSE = Path(__file__).resolve().parent.parent / "deploy" / "docker-compose.yml"


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text())


def test_only_app_joins_the_external_proxy_network():
    config = _compose()
    assert set(config["services"]) == {"app", "worker"}
    assert config["networks"] == {"curriculum-edge": {"external": True}}
    assert config["services"]["app"]["networks"] == {
        "default": {"aliases": ["curriculum-app"]},
        "curriculum-edge": {"aliases": ["curriculum-app"]},
    }
    assert "networks" not in config["services"]["worker"]
    assert "volumes" not in config and "configs" not in config


def test_worker_runs_the_loop_as_appuser_on_the_apps_data_and_stays_off_the_internet():
    doc = _compose()["services"]
    worker, app = doc["worker"], doc["app"]
    assert worker["image"] == app["image"]
    assert worker["command"] == ["python", "-m", "worker", "--scheduler"]
    # Not root: root-owned SQLite WAL files in /data would lock the app (uid 1000) out of its DB.
    assert worker["user"] == "1000:1000"
    assert "ports" not in worker and worker["restart"] == "unless-stopped"
    assert worker["env_file"] == app["env_file"]  # the one LOOP_JOBS_ENABLED switch is in .env
    assert worker["environment"]["CURRICULUM_DB_PATH"] == app["environment"]["CURRICULUM_DB_PATH"]
    assert worker["environment"]["WORKER_HANDLER_MODULES"] == "job_handlers_real"
    assert "LOOP_JOBS_ENABLED" not in worker["environment"]  # off until the server's .env says so
    assert set(worker["volumes"]) >= {v for v in app["volumes"] if "/data" in v}
    assert worker["stop_grace_period"] == "45s"


def test_every_container_log_is_size_capped():
    services = _compose()["services"]
    for name, svc in services.items():
        opts = svc["logging"]["options"]
        assert svc["logging"]["driver"] == "json-file", name
        assert opts["max-size"] == "10m" and opts["max-file"] == "3", name


def test_app_keeps_loopback_binding_for_deploy_probe():
    assert "127.0.0.1:3000:3000" in _compose()["services"]["app"]["ports"]


# --- Real validation, only where Docker works (GitHub's ubuntu runners have it) ---------------


def _docker_ok() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "compose", "version"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


needs_docker = pytest.mark.skipif(not _docker_ok(), reason="docker compose not available")


@needs_docker
def test_compose_renders_from_installed_manifest(tmp_path):
    install = tmp_path / "etc"
    install.mkdir()
    manifest = install / "docker-compose.yml"
    shutil.copy(COMPOSE, manifest)
    (tmp_path / ".env").write_text("EXAMPLE=present\n")
    sample = tmp_path / ".deploy.env"
    sample.write_text("IMAGE=example/app:test\n")
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--project-directory",
            str(tmp_path),
            "-p",
            "curriculum",
            "--env-file",
            str(sample),
            "-f",
            str(manifest),
            "config",
            "--format",
            "json",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    (tmp_path / "docker-compose.yml").symlink_to(manifest)
    operator = subprocess.run(
        ["docker", "compose", "--env-file", ".deploy.env", "config", "--format", "json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert operator.returncode == 0, operator.stderr
    assert json.loads(operator.stdout)["services"]["app"]["environment"]["EXAMPLE"] == "present"
    rendered = json.loads(result.stdout)
    assert rendered["networks"]["curriculum-edge"]["external"] is True
    for network in ("default", "curriculum-edge"):
        assert "curriculum-app" in rendered["services"]["app"]["networks"][network]["aliases"]
    for service in rendered["services"].values():
        assert service["environment"]["EXAMPLE"] == "present"
        assert service["image"] == "example/app:test"


@pytest.mark.parametrize(
    "failure", ["none", "health", "startup", "pull", "drift", "legacy", "invalid", "operator"]
)
def test_deploy_and_rollback_use_only_installed_manifest(tmp_path, failure):
    """Run the forced command in a scratch directory with fake Docker and health probes."""
    old, new = "a" * 40, "b" * 40
    (tmp_path / "current_sha").write_text(old + "\n")
    (tmp_path / "docker-compose.yml").write_text("legacy manifest")
    manifest = tmp_path / "installed.yml"
    shutil.copy(COMPOSE, manifest)
    script = COMPOSE.with_name("deploy.sh").read_text()
    script = script.replace("/srv/curriculum", str(tmp_path))
    script = script.replace("/etc/curriculum/docker-compose.yml", str(manifest))
    for name, body in {
        "docker": """
echo "$* $(cat .deploy.env)" >> calls
case "$*" in
  *pull*) [ "$FAIL" != pull ] ;;
  *"up -d"*) [ "$FAIL" != startup ] || grep -q "$OLD" .deploy.env ;;
esac
""",
        "curl": """
echo "$*" >> probes
[ "$FAIL" != health ] || grep -q "$OLD" .deploy.env
""",
        "sleep": "true",
        "flock": "true",
        "chown": "true",
    }.items():
        binary = tmp_path / name
        binary.write_text("#!/bin/sh\n" + body)
        binary.chmod(0o755)
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    if failure == "drift":
        manifest.write_text("# operator has a different manifest")
    command = {"legacy": new, "invalid": f"{new} {digest} extra"}.get(failure, f"{new} {digest}")
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "FAIL": failure, "OLD": old}
    args = ["bash", "-c", script, "deploy.sh"]
    if failure == "operator":
        env.pop("SSH_ORIGINAL_COMMAND", None)
        args.extend([new, digest])
    else:
        env["SSH_ORIGINAL_COMMAND"] = command
    (tmp_path / ".deploy.env").write_text("original")
    result = subprocess.run(
        args,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    if failure in {"drift", "legacy", "invalid"}:
        assert result.returncode == (1 if failure == "drift" else 2), result.stderr
        assert not (tmp_path / "calls").exists()
        assert (tmp_path / ".deploy.env").read_text() == "original"
        assert (tmp_path / "current_sha").read_text().strip() == old
        return
    success = failure in {"none", "operator"}
    assert result.returncode == (0 if success else 1), result.stderr
    expected = new if success else old
    assert (tmp_path / "current_sha").read_text().strip() == expected
    assert (tmp_path / ".deploy.env").read_text().strip().endswith(expected)
    calls = (tmp_path / "calls").read_text().splitlines()
    for call in calls:
        if call.startswith("compose"):
            assert f"-f {manifest}" in call
        assert "--remove-orphans" not in call and "prune" not in call
    if failure in ("startup", "health"):
        assert any("up -d" in call and old in call for call in calls)
    assert (tmp_path / "docker-compose.yml").read_text() == "legacy manifest"
    if (tmp_path / "probes").exists():
        assert all(
            "127.0.0.1:3000/api/health" in p for p in (tmp_path / "probes").read_text().splitlines()
        )


def test_bootstrap_leaves_proxy_and_network_to_operator(tmp_path):
    bootstrap = COMPOSE.with_name("bootstrap.sh")
    scratch = tmp_path / "bootstrap.sh"
    scratch.write_text(bootstrap.read_text().replace("/srv/curriculum", str(tmp_path)))
    shutil.copy(COMPOSE.with_name("deploy.sh"), tmp_path)
    result = subprocess.run(
        ["bash", str(scratch), "--dry-run", "--domain", "school.example.com"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "/etc/curriculum/docker-compose.yml" in result.stdout
    assert "caddy" not in result.stdout.lower()
    assert "network create" not in result.stdout
    (tmp_path / "docker-compose.yml").write_text("legacy")
    refused = subprocess.run(["bash", str(scratch), "--dry-run"], capture_output=True, text=True)
    assert refused.returncode == 1
    assert "existing Compose file" in refused.stderr


@pytest.mark.parametrize("ready", ["", "false", "TRUE", "true"])
def test_release_requires_explicit_readiness_before_ssh(ready):
    workflow = COMPOSE.parent.parent / ".github/workflows/build-and-release.yml"
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    guard, publish = jobs["deploy"]["steps"]
    assert guard["env"]["READY"] == "${{ vars.CURRICULUM_APP_ONLY_READY }}"
    result = subprocess.run(["bash", "-ec", guard["run"]], env={"READY": ready})
    assert result.returncode == (0 if ready == "true" else 1)
    assert "ssh -i" in publish["run"]
    assert publish["env"]["MANIFEST_SHA256"] == "${{ needs.build.outputs.manifest_sha256 }}"
    assert '"${GITHUB_SHA} ${MANIFEST_SHA256}"' in publish["run"]


def test_release_uses_digest_from_build_checkout(tmp_path):
    workflow = COMPOSE.parent.parent / ".github/workflows/build-and-release.yml"
    build = yaml.safe_load(workflow.read_text())["jobs"]["build"]
    assert build["outputs"]["manifest_sha256"] == "${{ steps.manifest.outputs.sha256 }}"
    step = next(step for step in build["steps"] if step.get("id") == "manifest")
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-ec", step["run"]],
        cwd=COMPOSE.parent.parent,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
        check=True,
    )
    assert (
        output.read_text().strip() == "sha256=" + hashlib.sha256(COMPOSE.read_bytes()).hexdigest()
    )
