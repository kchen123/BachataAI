"""M1 integration points: LLM context, beat alignment, dancer comparison, progress snapshot."""

import json

import numpy as np

from core.movement.integration import align_to_beats, compare_dancers, llm_context, progress_snapshot
from core.movement.pipeline import analyse_sequence
from core.movement.synthetic import Dancer, basic_couple, generate


def test_llm_context_is_compact_caveated_and_marks_kinds():
    seq, _ = basic_couple(duration=10)
    r = analyse_sequence(seq)
    ctx = llm_context(r, max_events=20)
    assert len(ctx["events_sample"]) <= 20
    assert ctx["caveats"] and "inferred" in ctx["instructions_for_model"]
    assert all(e["kind"] in ("measured", "derived", "inferred") for e in ctx["events_sample"])
    assert "series" not in json.dumps(ctx["dancers"])  # summaries only
    assert len(json.dumps(ctx)) < 40_000
    for d in ctx["dancers"]:
        assert "reliability" in d and "quality_flags" in d


def test_align_to_beats_on_and_off_beat():
    beats = list(np.arange(0, 10, 0.5))
    on = align_to_beats([1.0, 1.52, 2.0], beats)
    assert on["on_beat_ratio"] == 1.0 and abs(on["median_ms"]) <= 20
    late = align_to_beats([1.15, 2.15], beats)
    assert late["median_ms"] == 150.0 and late["on_beat_ratio"] == 0.0
    assert align_to_beats([], beats)["median_ms"] is None


def test_synthetic_steps_land_on_the_beat():
    seq, gt = generate([Dancer(segments=[("basic", 2)])], duration=9, bpm=120)
    r = analyse_sequence(seq, include_series=False)
    steps = [e["t"] for e in r["events"] if e["type"] in ("step", "tap")]
    beats = [0.5 + k * 0.5 for k in range(1, 18)]
    a = align_to_beats(steps, beats)
    assert a["on_beat_ratio"] >= 0.9


def test_compare_identical_vs_different_dancers():
    seq_a, _ = generate([Dancer(segments=[("basic", 2)])], duration=9)
    seq_b, _ = generate([Dancer(segments=[("basic", 2)])], duration=9)
    seq_c, _ = generate([Dancer(elbow_mean_deg=60, knee_dip_m=0.1, segments=[("basic", 2)])], duration=9)
    ra, rb, rc = (analyse_sequence(s) for s in (seq_a, seq_b, seq_c))
    same = compare_dancers(ra, rb)
    diff = compare_dancers(ra, rc)
    assert same["dtw_distance"] < diff["dtw_distance"]
    assert diff["mean_abs_difference"]["angle.left_elbow"] > 30


def test_progress_snapshot_fields():
    seq, _ = basic_couple(duration=6)
    snap = progress_snapshot(analyse_sequence(seq, include_series=False))
    assert len(snap) == 2
    assert {"cadence_steps_per_min", "analysis_version", "quality_flags"} <= set(snap[0])
