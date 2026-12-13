from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shortloop.config import Settings
from shortloop.llm.fake import DemoLLM
from shortloop.pipeline import Pipeline
from shortloop.render.timeline import Timeline
from shortloop.store import Repository
from shortloop.voice.silent import SilentVoice
from shortloop.web.app import create_app


class FileRenderer:
    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path:
        output.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return output


class BrokenRenderer:
    def render(self, timeline: Timeline, audio: Path, work_dir: Path, output: Path) -> Path:
        raise RuntimeError("encoder crashed")


def make_client(settings: Settings, renderer: object) -> TestClient:
    def factory() -> Pipeline:
        return Pipeline(
            settings,
            llm=DemoLLM(),
            voice=SilentVoice(),
            renderer=renderer,  # type: ignore[arg-type]
            repository=Repository.at(settings.database),
        )

    return TestClient(create_app(settings, factory))


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return make_client(settings, FileRenderer())


def run_job(client: TestClient, **body: object) -> dict[str, object]:
    started = client.post("/api/jobs", json=body)
    assert started.status_code == 202
    job_id = started.json()["id"]
    client.app.state.jobs.wait(job_id, timeout=60)  # type: ignore[attr-defined]
    return client.get(f"/api/jobs/{job_id}").json()  # type: ignore[no-any-return]


def test_index_and_health(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200 and "shortloop" in page.text and "/api/report" in page.text
    assert client.get("/api/health").json()["ok"] is True


def test_job_makes_a_video_the_panel_can_play(client: TestClient) -> None:
    job = run_job(client, topic="Why bread goes stale")
    assert job["status"] == "done" and job["progress"] == 1.0
    assert [s["name"] for s in job["steps"]] == ["plan", "ideas", "script", "speech", "timeline", "render"]  # type: ignore[index, union-attr]

    videos = client.get("/api/videos").json()
    assert [v["id"] for v in videos] == [job["id"]] and videos[0]["status"] == "made"
    detail = client.get(f"/api/videos/{job['id']}").json()
    assert detail["decisions"] and detail["script"]["scenes"] and detail["llm"]["calls"] >= 1
    played = client.get(detail["file"])
    assert played.status_code == 200 and played.headers["content-type"] == "video/mp4"
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]


def test_failed_job_reports_the_reason(settings: Settings) -> None:
    job = run_job(make_client(settings, BrokenRenderer()))
    assert job["status"] == "failed" and "encoder crashed" in str(job["error"])


def test_unknown_arm_and_missing_things_are_rejected(client: TestClient) -> None:
    assert client.post("/api/jobs", json={"arms": {"hook": "nope"}}).status_code == 422
    assert client.get("/api/jobs/missing").status_code == 404
    assert client.get("/api/videos/missing").status_code == 404
    assert client.post("/api/videos/missing/publish", json={"platform_id": "x"}).status_code == 404


def test_publish_import_and_report(client: TestClient) -> None:
    job = run_job(client)
    vid = str(job["id"])
    assert (
        client.post(f"/api/videos/{vid}/publish", json={"platform_id": "yt1"}).json()["status"] == "published"
    )

    payload = {
        "yt1": {
            "metrics": {"views": 900, "avg_view_percentage": 74.0},
            "retention": [[0, 1], [0.5, 0.7], [1, 0.4]],
        },
        "other": {"metrics": {"views": 1}},
    }
    imported = client.post("/api/metrics/import", json=payload).json()
    assert imported == {"updated": [vid], "unknown": ["other"]}
    detail = client.get(f"/api/videos/{vid}").json()
    assert detail["status"] == "measured" and detail["metrics"]["views"] == 900 and detail["retention"]

    bad = client.post("/api/metrics/import", json={"yt1": {"metrics": {"views": "many"}}})
    assert bad.status_code == 422

    report = client.get("/api/report").json()
    assert report["measured"] == 1 and report["made"] == 1
    names = {d["name"] for d in report["dimensions"]}
    assert names and {d["dimension"] for d in report["next"]} == names
    for dim in report["dimensions"]:
        assert sum(a["n"] for a in dim["arms"]) == 1
