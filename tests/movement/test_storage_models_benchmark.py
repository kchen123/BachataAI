"""M1: compact storage, content-addressed caching, model adapters, benchmark harness."""

import json

import numpy as np

from core.movement import benchmark
from core.movement.models import REGISTRY, BLAZEPOSE33, StoredPoseJsonAdapter, blazepose_to_paso, coverage_table
from core.movement.pipeline import analyse
from core.movement.schema import PoseSequence, merged_config, to_pose_json
from core.movement.storage import (
    LocalCache, MemoryCache, analysis_key, cached_analysis, decode_compact, dumps_result, encode_compact,
    loads_result, pose_key, sha256_bytes,
)
from core.movement.synthetic import Dancer, basic_couple, generate


def test_compact_roundtrip_precision_and_size():
    seq, _ = basic_couple(duration=4, noise=0.002)
    seq.xy[5:9, 1, 9] = np.nan
    seq.conf[5:9, 1, 9] = 0
    blob = encode_compact(seq)
    back = decode_compact(blob)
    m = np.isfinite(seq.xy)
    assert (np.isfinite(back.xy) == m).all()
    assert np.max(np.abs(back.xy[m] - seq.xy[m])) < 2e-5 * seq.aspect
    assert np.max(np.abs(back.conf - seq.conf)) <= 1 / 255
    assert back.track_ids == seq.track_ids and back.layout == seq.layout
    assert len(blob) * 10 < len(json.dumps(to_pose_json(seq)))


def test_analysis_on_compact_matches_json():
    seq, _ = basic_couple(duration=4)
    a = analyse(to_pose_json(seq), aspect=seq.aspect, include_series=False)
    from core.movement.pipeline import analyse_sequence
    b = analyse_sequence(decode_compact(encode_compact(seq)), include_series=False)
    assert a["dancers"][0]["summary"]["steps"] == b["dancers"][0]["summary"]["steps"]


def test_cache_keys_change_with_content_config_and_version(monkeypatch):
    cfg = merged_config(None)
    k1 = analysis_key("a" * 64, cfg)
    assert k1 == analysis_key("a" * 64, merged_config(None))
    assert k1 != analysis_key("b" * 64, cfg)
    assert k1 != analysis_key("a" * 64, merged_config({"min_confidence": 0.4}))
    assert k1 != analysis_key("a" * 64, cfg, {"aspect": 1.78})
    import core.movement.schema as schema
    monkeypatch.setattr(schema, "ANALYSIS_VERSION", "9.9.9")
    assert k1 != analysis_key("a" * 64, cfg)
    assert pose_key("v" * 64, "yolo26x-pose", {"stride": 1}) != pose_key("v" * 64, "rtmpose-halpe26", {"stride": 1})


def test_cached_analysis_computes_once(tmp_path):
    calls = []

    def compute():
        calls.append(1)
        return {"x": 1}

    for cache in (MemoryCache(), LocalCache(str(tmp_path))):
        calls.clear()
        r1, hit1 = cached_analysis(cache, b"pose-bytes", compute, merged_config(None))
        r2, hit2 = cached_analysis(cache, b"pose-bytes", compute, merged_config(None))
        assert (r1, hit1, r2, hit2) == ({"x": 1}, False, {"x": 1}, True)
        assert len(calls) == 1
        cached_analysis(cache, b"other-bytes", compute, merged_config(None))
        assert len(calls) == 2


def test_cache_recovers_from_corrupt_entry():
    cache = MemoryCache()
    key = analysis_key(sha256_bytes(b"p"), merged_config(None))
    cache.put(key, b"not gzip")
    r, hit = cached_analysis(cache, b"p", lambda: {"ok": True}, merged_config(None))
    assert r == {"ok": True} and hit is False


def test_result_serialisation_is_strict_json():
    seq, _ = basic_couple(duration=3)
    r = analyse(to_pose_json(seq), aspect=seq.aspect)
    assert loads_result(dumps_result(r)) == json.loads(json.dumps(r))


def test_registry_marks_production_and_licences():
    prod = [m for m in REGISTRY.values() if m.status == "production"]
    assert [m.id for m in prod] == ["yolo26x-pose"]
    assert "AGPL" in prod[0].code_licence
    for m in REGISTRY.values():
        assert m.code_licence and m.weights_licence and m.commercial_status in ("ok", "review", "blocked", "paid")
    assert any(r["feet"] for r in coverage_table())


def test_stored_pose_adapter_and_blazepose_remap():
    seq, _ = generate([Dancer(segments=[])], duration=1)
    s = StoredPoseJsonAdapter().load(to_pose_json(seq), aspect=seq.aspect)
    assert s.source["model"] == "yolo26x-pose" and s.layout == "coco17"
    T = 5
    xy = np.random.default_rng(0).random((T, 1, 33, 2))
    blaze = PoseSequence(layout="coco17", timestamps=np.arange(T) / 30, frame_nums=np.arange(T), xy=xy,
                         conf=np.ones((T, 1, 33)), track_ids=[0], roles=[None])
    out = blazepose_to_paso(blaze)
    assert out.layout == "halpe26"
    np.testing.assert_array_equal(out.point("left_heel", 0)[0], xy[:, 0, BLAZEPOSE33.index("left_heel")])
    np.testing.assert_array_equal(out.point("left_wrist", 0)[0], xy[:, 0, BLAZEPOSE33.index("left_wrist")])
    assert np.isnan(out.point("neck", 0)[0]).all()


def test_benchmark_runs_and_reports_ground_truth(tmp_path):
    report = benchmark.run(clips_dir=str(tmp_path), synthetic=True)
    names = [s["name"] for s in report["scenarios"]]
    assert "crossing_occlusion_idswap" in names
    cross = next(s for s in report["scenarios"] if s["name"] == "crossing_occlusion_idswap")
    assert cross["tracking"]["identity_accuracy"] >= 0.99
    clean = next(s for s in report["scenarios"] if s["name"] == "couple_basic_clean")
    assert clean["accuracy_vs_ground_truth"]["dancer0"]["steps"]["recall"] >= 0.9
    md = benchmark.to_markdown(report)
    assert "No authorised real clips" in md


def test_benchmark_skips_unauthorised_and_evaluates_authorised(tmp_path):
    seq, _ = basic_couple(duration=4)
    pj = json.dumps(to_pose_json(seq))
    (tmp_path / "scraped.pose.json").write_text(pj)
    (tmp_path / "ours.pose.json").write_text(pj)
    (tmp_path / "ours.meta.json").write_text(json.dumps({"authorised": True, "aspect": seq.aspect}))
    report = benchmark.run(clips_dir=str(tmp_path), synthetic=False)
    assert [c["name"] for c in report["clips"]] == ["ours"]
    assert report["skipped_clips"][0]["name"] == "scraped"
    clip = report["clips"][0]
    assert "stability" in clip and "accuracy_vs_ground_truth" not in clip  # no annotations → no accuracy claims
