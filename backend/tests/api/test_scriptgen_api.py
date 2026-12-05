"""Script-generation job API tests (offline router LLM, tmp scripts dir)."""

import json
import time

import pytest
from app.api.app import create_app
from app.api.scriptgen_jobs import ScriptGenJobStore
from app.core.llm.fake import FakeLLM
from fastapi.testclient import TestClient

from ..core.scriptgen.test_stages import CLUES, CONCEPT, FACTS, KILLER, SUSPECT, VICTIM


def _router(messages):
    sys = messages[0].content
    user = messages[-1].content
    if "推理玩家" in sys:
        return json.dumps(
            {"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": "t_motive"},
            ensure_ascii=False,
        )
    if "质检编辑" in sys:
        return json.dumps({
            "solvability": 8, "motive_strength": 7, "red_herring_balance": 7,
            "goal_coherence": 8, "overall": 7.6, "issues": [], "verdict": "pass",
        }, ensure_ascii=False)
    if "修复师" in sys:
        return "{}"
    if "策划" in sys:
        return json.dumps(CONCEPT, ensure_ascii=False)
    if "事实架构师" in sys:
        return json.dumps(FACTS, ensure_ascii=False)
    if "角色设计师" in sys:
        if "设计死者" in user:
            return json.dumps(VICTIM, ensure_ascii=False)
        if "该角色是凶手" in user:
            return json.dumps(KILLER, ensure_ascii=False)
        return json.dumps(SUSPECT, ensure_ascii=False)
    if "线索设计师" in sys:
        return json.dumps(CLUES, ensure_ascii=False)
    return "（角色回复）"


@pytest.fixture
def client(tmp_path):
    app = create_app(llm=FakeLLM(_router))
    app.state.scriptgen_jobs = ScriptGenJobStore(FakeLLM(_router), scripts_dir=tmp_path)
    return TestClient(app), tmp_path


def _wait_done(client, job_id, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/scriptgen/{job_id}").json()
        if data["status"] != "running":
            return data
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s: {data}")


def test_start_and_complete_generation(client):
    c, tmp_path = client
    r = c.post("/api/scriptgen", json={"theme": "民国戏班", "players": 2})
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    data = _wait_done(c, job_id)
    assert data["status"] == "done"
    assert data["progress"]  # stage progress lines captured
    result = data["result"]
    assert result["script"]["title"] == "梨园惊变"
    assert result["script"]["killer_id"] == "qin_shi"
    assert result["critic"]["verdict"] == "pass"
    assert result["playtest"]["solved"] is True

    # YAML written and valid
    out = tmp_path / f"{data['script_id']}.yaml"
    assert out.exists()
    from app.core.scripts.loader import load_script

    script = load_script(data["script_id"], scripts_dir=tmp_path)
    assert script.title == "梨园惊变"


def test_script_id_uniqueness(client):
    c, _tmp = client
    r1 = c.post("/api/scriptgen", json={"theme": "民国戏班", "players": 2})
    _wait_done(c, r1.json()["job_id"])
    r2 = c.post("/api/scriptgen", json={"theme": "民国戏班", "players": 2})
    assert r2.json()["script_id"] != r1.json()["script_id"]


def test_unknown_job_404(client):
    c, _ = client
    assert c.get("/api/scriptgen/nope").status_code == 404
    assert c.get("/api/scriptgen/nope/stream").status_code == 404


def test_progress_stream_sse(client):
    c, _ = client
    r = c.post("/api/scriptgen", json={"theme": "民国戏班", "players": 2})
    job_id = r.json()["job_id"]
    with c.stream("GET", f"/api/scriptgen/{job_id}/stream") as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: progress" in body
    assert "event: done" in body
    done_line = next(
        ln for ln in body.splitlines() if ln.startswith("data:") and '"status"' in ln
    )
    payload = json.loads(done_line.removeprefix("data:").strip())
    assert payload["status"] == "done"


def test_failed_generation_surfaces_error(tmp_path):
    app = create_app(llm=FakeLLM("不是JSON"))
    app.state.scriptgen_jobs = ScriptGenJobStore(FakeLLM("不是JSON"), scripts_dir=tmp_path)
    c = TestClient(app)
    r = c.post("/api/scriptgen", json={"theme": "民国戏班", "players": 2})
    data = _wait_done(c, r.json()["job_id"])
    assert data["status"] == "failed"
    assert data["error"]
