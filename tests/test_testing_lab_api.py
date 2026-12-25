"""Testing-page movement lab: synthetic demo, real-clip import, annotations, benchmark save. Offline."""

import json

import numpy as np
import pytest

from test_security import app, db, login, users, video  # noqa: F401  (pytest fixtures)

from core.movement import demo
from core.movement.schema import to_pose_json
from core.movement.synthetic import Dancer, generate


@pytest.fixture
def client(app):  # noqa: F811
    return app.test_client()


# ── demo builder (pure) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("scenario", list(demo.SCENARIOS))
def test_every_scenario_builds_labelled_and_scored(scenario):
    out = demo.build(scenario, {"duration": 8})
    assert out["synthetic"] is True and "SYNTHETIC" in out["label"]
    assert out["pose"]["frames"] and out["analysis"]["schema"] == "paso.movement.v1"
    assert "not establish real-world accuracy" in out["ground_truth"]["note"]
    assert out["ground_truth"]["accuracy"]["dancer0"]["steps"]["n_true"] > 0
    json.dumps(out, allow_nan=False)


def test_demo_params_are_clamped_and_applied():
    out = demo.build("basic", {"bpm": 999, "noise_px": -3, "missing": 0.9, "duration": 6, "bogus": 1})
    assert out["params"]["bpm"] == 180 and out["params"]["noise_px"] == 0 and out["params"]["missing"] == 0.5
    assert "bogus" not in out["params"]
    with pytest.raises(ValueError):
        demo.build("nope")


def test_demo_double_turn_and_timing_scenarios():
    turn = demo.build("double_turn")
    acc = turn["ground_truth"]["accuracy"]["dancer1"]["turns"]
    assert acc["n_true"] == 1 and acc["matched"] == 1 and acc["rotation_correct"] == 1
    late = demo.build("timing", {"follow_delay": 0.2})
    assert late["analysis"]["pairs"][0]["summary"]["step_timing_offset_ms_median"] > 100


def test_step_landing_times_are_not_late():
    seq, gt = generate([Dancer(segments=[("basic", 2)])], duration=9)
    from core.movement.pipeline import analyse_sequence
    r = analyse_sequence(seq, include_series=False)
    det = [e["t"] for e in r["events"] if e["type"] in ("step", "tap")]
    truth = [s["t"] for s in gt["dancers"][0]["steps"] + gt["dancers"][0]["taps"]]
    offs = [min(det, key=lambda d: abs(d - t)) - t for t in truth]
    assert abs(np.median(offs)) <= 0.035 and max(abs(o) for o in offs) <= 0.07


# ── API ──────────────────────────────────────────────────────────────────────

def test_demo_api_admin_only(client, users):  # noqa: F811
    login(client, users["alice"])
    assert client.get("/api/testing/movement/scenarios").status_code == 403
    assert client.post("/api/testing/movement/demo", json={"scenario": "basic"}).status_code == 403
    login(client, users["admin"])
    assert client.get("/api/testing/movement/scenarios").get_json()["scenarios"]
    r = client.post("/api/testing/movement/demo", json={"scenario": "single_turn", "params": {"duration": 8}})
    body = r.get_json()
    assert r.status_code == 200 and body["synthetic"] and body["llm"]["caveats"]
    assert client.post("/api/testing/movement/demo", json={"scenario": "x"}).status_code == 400


def test_import_analyse_and_score_against_annotations(client, users):  # noqa: F811
    seq, gt = generate([Dancer(segments=[("basic", 1)])], duration=5)
    pose = to_pose_json(seq)
    login(client, users["admin"])
    ann = {"dancers": [{"steps": [s["t"] for s in gt["dancers"][0]["steps"]],
                        "taps": [s["t"] for s in gt["dancers"][0]["taps"]], "turns": []}]}
    r = client.post("/api/testing/movement/analyse", json={"pose": pose, "aspect": seq.aspect, "annotations": ann})
    body = r.get_json()
    assert r.status_code == 200 and body["synthetic"] is False
    assert body["analysis"]["input"]["aspect_known"] is True
    assert body["accuracy_vs_annotations"]["dancer0"]["steps"]["recall"] == 1.0
    assert client.post("/api/testing/movement/analyse", json={"pose": {"frames": []}}).status_code == 400
    assert client.post("/api/testing/movement/analyse", json={"pose": "x"}).status_code == 400


def test_benchmark_clip_save_rules(client, users, tmp_path, monkeypatch):  # noqa: F811
    import backend.routers.testing_lab as tl
    monkeypatch.setattr(tl, "CLIPS_DIR", tmp_path / "benchmarks" / "clips")
    login(client, users["admin"])
    pose = to_pose_json(generate([Dancer(segments=[])], duration=1)[0])
    ok = {"name": "founders_basic_01", "pose": pose, "meta": {"authorised": True, "aspect": 1.78, "secret": "x"}}
    assert client.post("/api/testing/movement/benchmark-clip", json={**ok, "meta": {"authorised": False}}).status_code == 400
    assert client.post("/api/testing/movement/benchmark-clip", json={**ok, "name": "../evil"}).status_code == 400
    r = client.post("/api/testing/movement/benchmark-clip", json=ok)
    assert r.status_code == 200
    meta = json.loads((tmp_path / "benchmarks" / "clips" / "founders_basic_01.meta.json").read_text())
    assert meta == {"authorised": True, "aspect": 1.78}  # unknown fields dropped
    assert client.post("/api/testing/movement/benchmark-clip", json=ok).status_code == 409
    monkeypatch.setenv("K_SERVICE", "bachataai")
    assert client.post("/api/testing/movement/benchmark-clip", json={**ok, "overwrite": True}).status_code == 403
    login(client, users["alice"])
    monkeypatch.delenv("K_SERVICE")
    assert client.post("/api/testing/movement/benchmark-clip", json=ok).status_code == 403


def test_testing_lab_api_admin_only_error_shape(client, users):  # noqa: F811
    # The /testing page is a React route now; its API is admin-only with a JSON 403.
    login(client, users["alice"])
    r = client.get("/api/testing/movement/scenarios")
    assert r.status_code == 403 and r.get_json()["error"] == "forbidden"
    login(client, users["admin"])
    body = client.get("/api/testing/movement/scenarios").get_json()
    assert body["scenarios"] and "defaults" in body and "limits" in body


def test_import_script_requires_authorisation_and_writes_meta(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("ibc", "scripts/import_benchmark_clip.py")
    ibc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ibc)
    monkeypatch.setattr(ibc, "CLIPS", tmp_path)
    monkeypatch.setattr(ibc, "ROOT", tmp_path)
    pose = tmp_path / "in.json"
    pose.write_text(json.dumps(to_pose_json(generate([Dancer(segments=[])], duration=1)[0])))
    ann = tmp_path / "ann.json"
    ann.write_text(json.dumps({"authorised": True, "annotations": {"dancers": [{"steps": [1.0], "taps": [], "turns": []}]}}))
    with pytest.raises(SystemExit):
        ibc.main(["clip1", str(pose)])
    ibc.main(["clip1", str(pose), "--authorised", "--aspect", "1.7778", "--annotations", str(ann)])
    meta = json.loads((tmp_path / "clip1.meta.json").read_text())
    assert meta["authorised"] is True and meta["annotations"]["dancers"][0]["steps"] == [1.0]
    with pytest.raises(SystemExit):
        ibc.main(["clip1", str(pose), "--authorised"])
