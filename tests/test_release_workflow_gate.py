"""Release orchestration must reuse only exact-commit successful CI."""
import io
import json
import runpy
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def workflow():
    return yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())


def test_release_dispatch_and_pinned_checks():
    data = workflow()
    trigger = data.get("on", data.get(True))
    assert trigger["workflow_dispatch"]["inputs"]["release_tag"]["required"] is True
    jobs = data["jobs"]
    assert "test" not in jobs
    assert set(jobs) == {"verify-ci", "chart-quality", "release"}
    assert jobs["verify-ci"]["permissions"] == {"actions": "read", "contents": "read"}
    for name in ("chart-quality", "release"):
        assert "verify-ci" in jobs[name]["needs"]
    chart_quality = jobs["chart-quality"]
    checkout = next(s for s in chart_quality["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "${{ needs.verify-ci.outputs.sha }}"
    release = jobs["release"]
    assert "chart-quality" in release["needs"]
    publish = next(s for s in release["steps"] if s.get("uses", "").startswith("softprops/"))
    assert publish["with"]["tag_name"] == "${{ needs.verify-ci.outputs.tag }}"
    assert "files" not in publish["with"]
    assert "fail_on_unmatched_files" not in publish["with"]


@pytest.mark.parametrize("head,status,conclusion,path,accepted", [
    (SHA, "completed", "success", ".github/workflows/test.yml", True),
    ("b" * 40, "completed", "success", ".github/workflows/test.yml", False),
    (SHA, "in_progress", "success", ".github/workflows/test.yml", False),
    (SHA, "completed", "failure", ".github/workflows/test.yml", False),
    (SHA, "completed", "success", ".github/workflows/other.yml", False),
])
@pytest.mark.parametrize("annotated", [False, True])
def test_gate_requires_exact_success(monkeypatch, tmp_path, head, status, conclusion, path, accepted, annotated):
    step = workflow()["jobs"]["verify-ci"]["steps"][0]
    code = step["run"].split("python - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "release_gate.py"
    script.write_text(code)
    output = tmp_path / "output"
    for key, value in {"GH_REPO": "owner/repo", "GH_TOKEN": "synthetic", "GH_API_URL": "https://api.example", "RELEASE_TAG": "v1.10.1", "GITHUB_OUTPUT": str(output)}.items():
        monkeypatch.setenv(key, value)
    urls = []
    def request(req, timeout):
        assert timeout == 30
        url = req.full_url
        urls.append(url)
        if "/git/ref/tags/" in url:
            value = {"object": {"type": "tag" if annotated else "commit", "sha": "c" * 40 if annotated else SHA}}
        elif "/git/tags/" in url:
            value = {"object": {"type": "commit", "sha": SHA}}
        else:
            assert "/actions/workflows/test.yml/runs?head_sha=" + SHA in url
            value = {"workflow_runs": [{"head_sha": head, "status": status, "conclusion": conclusion, "path": path, "html_url": "https://example/run"}]}
        return io.BytesIO(json.dumps(value).encode())
    monkeypatch.setattr(urllib.request, "urlopen", request)
    if accepted:
        runpy.run_path(str(script), run_name="__main__")
        assert output.read_text() == f"sha={SHA}\ntag=v1.10.1\n"
    else:
        with pytest.raises(SystemExit):
            runpy.run_path(str(script), run_name="__main__")
        assert not output.exists()


def test_publication_uses_existing_tag_without_workflow_restricted_target():
    release = workflow()["jobs"]["release"]
    publish = next(s for s in release["steps"] if s.get("uses", "").startswith("softprops/"))
    assert "target_commitish" not in publish["with"]
    guard = next(s for s in release["steps"] if s["name"] == "Recheck existing immutable tag before publication")
    assert guard["env"]["EXPECTED_SHA"] == "${{ needs.verify-ci.outputs.sha }}"
    assert guard["env"]["RELEASE_TAG"] == "${{ needs.verify-ci.outputs.tag }}"
    assert release["steps"].index(guard) < release["steps"].index(publish)


@pytest.mark.parametrize("tag_sha", [SHA, "b" * 40])
@pytest.mark.parametrize("annotated", [False, True])
def test_publication_rejects_a_moved_tag(monkeypatch, tmp_path, tag_sha, annotated):
    steps = workflow()["jobs"]["release"]["steps"]
    guard = next((s for s in steps if s["name"] == "Recheck existing immutable tag before publication"), None)
    assert guard is not None, "Publication must recheck the existing tested tag"
    code = guard["run"].split("python - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "publish_guard.py"
    script.write_text(code)
    for key, value in {"GH_REPO": "owner/repo", "GH_TOKEN": "synthetic", "GH_API_URL": "https://api.example", "RELEASE_TAG": "v1.10.2", "EXPECTED_SHA": SHA}.items():
        monkeypatch.setenv(key, value)
    def request(req, timeout):
        assert timeout == 30
        obj = {"type": "commit", "sha": tag_sha}
        if annotated and "/git/ref/tags/" in req.full_url:
            obj = {"type": "tag", "sha": "c" * 40}
        return io.BytesIO(json.dumps({"object": obj}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", request)
    if tag_sha == SHA:
        runpy.run_path(str(script), run_name="__main__")
    else:
        with pytest.raises(SystemExit, match="Existing tag no longer matches"):
            runpy.run_path(str(script), run_name="__main__")


def test_publication_refuses_to_replace_an_existing_release(monkeypatch, tmp_path):
    release = workflow()["jobs"]["release"]
    steps = release["steps"]
    publish = next(s for s in steps if s.get("uses", "").startswith("softprops/"))
    guard = next(s for s in steps if s["name"] == "Refuse to publish over an existing release")
    assert steps.index(guard) < steps.index(publish)
    code = guard["run"].split("python - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "existing_release_guard.py"
    script.write_text(code)
    for key, value in {"GH_REPO": "owner/repo", "GH_TOKEN": "synthetic", "GH_API_URL": "https://api.example", "RELEASE_TAG": "v1.10.4"}.items():
        monkeypatch.setenv(key, value)

    def request(req, timeout):
        assert timeout == 30
        assert req.full_url == "https://api.example/repos/owner/repo/releases/tags/v1.10.4"
        return io.BytesIO(b'{"id": 1}')

    monkeypatch.setattr(urllib.request, "urlopen", request)
    with pytest.raises(SystemExit, match="immutable releases cannot be rewritten"):
        runpy.run_path(str(script), run_name="__main__")


@pytest.mark.parametrize("status,allowed", [(404, True), (403, False), (500, False)])
def test_publication_allows_missing_release_and_rejects_other_api_errors(
    monkeypatch, tmp_path, status, allowed,
):
    guard = next(
        s for s in workflow()["jobs"]["release"]["steps"]
        if s["name"] == "Refuse to publish over an existing release"
    )
    code = guard["run"].split("python - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "release_lookup_guard.py"
    script.write_text(code)
    for key, value in {"GH_REPO": "owner/repo", "GH_TOKEN": "synthetic", "GH_API_URL": "https://api.example", "RELEASE_TAG": "v1.10.5"}.items():
        monkeypatch.setenv(key, value)

    def request(req, timeout):
        assert timeout == 30
        raise urllib.error.HTTPError(req.full_url, status, "synthetic", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", request)
    if allowed:
        runpy.run_path(str(script), run_name="__main__")
    else:
        with pytest.raises(urllib.error.HTTPError) as error:
            runpy.run_path(str(script), run_name="__main__")
        assert error.value.code == status


def test_hotfix_qualification_runs_source_and_browser_release_checks():
    data = yaml.safe_load((ROOT / ".github/workflows/hotfix.yml").read_text())
    steps = data["jobs"]["qualify"]["steps"]
    install = next(step for step in steps if "pip install" in step.get("run", ""))
    assert "-r paydirt-web/backend/requirements.txt" in install["run"]
    assert "pytest" in install["run"] and '"httpx<0.28"' in install["run"]
    release_run = next(
        step["run"] for step in steps if "test_release_workflow_gate.py" in step.get("run", "")
    )
    for path in (
        "tests/test_desktop_installer_removal.py",
        "tests/test_release_workflow_gate.py",
        "tests/test_cli.py",
        "tests/test_browser_spike_build.py",
    ):
        assert path in release_run
    staging = next(
        step["run"] for step in steps if "build_browser_spike.py" in step.get("run", "")
    )
    assert "--output .ai-audits/browser-spike/hotfix-staging" in staging
    backend_run = next(
        step["run"] for step in steps if "test_launcher.py" in step.get("run", "")
    )
    assert "tests/test_launcher.py" in backend_run
    assert "tests/test_path_confinement.py" in backend_run


@pytest.mark.parametrize("event,run_event,head,accepted", [
    ("workflow_dispatch", "workflow_dispatch", SHA, True),
    ("push", "workflow_dispatch", SHA, False),
    ("workflow_dispatch", "push", SHA, False),
    ("workflow_dispatch", "workflow_dispatch", "b" * 40, False),
])
def test_manual_hotfix_qualification(monkeypatch, tmp_path, event, run_event, head, accepted):
    data = workflow()
    trigger = data.get("on", data.get(True))
    option = trigger["workflow_dispatch"]["inputs"]["qualification_workflow"]
    assert option["default"] == "test.yml"
    assert option["options"] == ["test.yml", "hotfix.yml"]
    code = data["jobs"]["verify-ci"]["steps"][0]["run"].split("python - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "gate.py"
    script.write_text(code)
    output = tmp_path / "output"
    for key, value in {"GH_REPO": "owner/repo", "GH_TOKEN": "synthetic", "GH_API_URL": "https://api.example", "RELEASE_TAG": "v1.10.3", "GITHUB_OUTPUT": str(output), "QUALIFICATION_WORKFLOW": "hotfix.yml", "RELEASE_EVENT_NAME": event}.items():
        monkeypatch.setenv(key, value)
    def request(req, timeout):
        if "/git/ref/tags/" in req.full_url:
            value = {"object": {"type": "commit", "sha": SHA}}
        else:
            assert "/actions/workflows/hotfix.yml/runs?head_sha=" + SHA in req.full_url
            value = {"workflow_runs": [{"head_sha": head, "status": "completed", "conclusion": "success", "path": ".github/workflows/hotfix.yml", "event": run_event, "html_url": "https://example/run"}]}
        return io.BytesIO(json.dumps(value).encode())
    monkeypatch.setattr(urllib.request, "urlopen", request)
    if accepted:
        runpy.run_path(str(script), run_name="__main__")
        assert output.read_text() == f"sha={SHA}\ntag=v1.10.3\n"
    else:
        with pytest.raises(SystemExit):
            runpy.run_path(str(script), run_name="__main__")
        assert not output.exists()


def test_backend_runtime_manifest_keeps_compatible_fastapi_and_models_pinned():
    requirements = (ROOT / "paydirt-web/backend/requirements.txt").read_text().splitlines()
    assert "fastapi==0.109.0" in requirements
    assert "pydantic==2.5.0" in requirements
    assert "uvicorn[standard]==0.27.0" in requirements


def test_release_body_prioritizes_browser_play_and_source_install():
    publish = next(step for step in workflow()["jobs"]["release"]["steps"]
                   if step.get("uses", "").startswith("softprops/"))
    body = publish["with"]["body"]
    assert body.index("https://rtulloh.github.io/paydirt/") < body.index("Play from source")
    assert "browser profile" in body and "Export" in body
    assert "Desktop installers are retired" in body
    assert "Optional desktop downloads" not in body
    assert "not notarized" not in body and "xattr" not in body and "spctl --master-disable" not in body
