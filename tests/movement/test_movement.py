"""M1 movement intelligence: synthetic ground-truth tests (no network, no GCS, no GPU)."""

import json

import numpy as np
import pytest

from core.movement import kinematics as kin
from core.movement.pipeline import analyse, analyse_sequence, prepare
from core.movement.schema import (
    DEFAULT_CONFIG, PoseSequence, from_pose_json, merged_config, to_pose_json, SCHEMA_VERSION,
)
from core.movement.smoothing import OneEuroFilter, causal_smooth, ema, fill_gaps, zero_phase_smooth
from core.movement.synthetic import Dancer, basic_couple, generate
from core.movement.tracking import retrack, suspected_swaps

CFG = merged_config(None)


def _events(r, dancer, type_):
    return [e for e in r["events"] if e["dancer"] == dancer and e["type"] == type_]


def _hits(detected, truth, tol=0.12):
    return sum(1 for t in truth if any(abs(t - d) <= tol for d in detected))


# ── geometry ─────────────────────────────────────────────────────────────────

def test_angle_at_known_values():
    b = np.zeros((3, 2))
    a = np.array([[1, 0], [1, 0], [1, 0]], dtype=float)
    c = np.array([[0, 1], [-1, 0], [1, 1]], dtype=float)
    np.testing.assert_allclose(kin.angle_at(a, b, c), [90, 180, 45], atol=1e-9)


def test_angle_at_missing_is_nan():
    a = np.array([[np.nan, 0.0]])
    assert np.isnan(kin.angle_at(a, np.zeros((1, 2)), np.ones((1, 2))))[0]


def test_elbow_angle_matches_ground_truth_facing_camera():
    seq, gt = generate([Dancer(segments=[])], duration=4)
    ds = kin.dancer_series(seq, 0, CFG)
    measured = ds["series"]["angle.left_elbow"]["values"]
    truth = gt["dancers"][0]["elbow_deg"]
    assert np.nanmax(np.abs(measured - truth)) < 0.5


def test_knee_angle_side_view_matches_ground_truth():
    seq, gt = generate([Dancer(yaw0=np.pi / 2, knee_dip_m=0.08, segments=[])], duration=4)
    ds = kin.dancer_series(seq, 0, CFG)
    measured = ds["series"]["angle.left_knee"]["values"]
    truth = gt["dancers"][0]["knee_deg"][:, 0]
    assert np.nanmax(np.abs(measured - truth)) < 1.5
    assert np.nanmax(truth) - np.nanmin(truth) > 5  # the knees actually bend in this fixture


def test_angular_velocity_sign_and_scale():
    seq, gt = generate([Dancer(segments=[])], duration=4)
    ds = kin.dancer_series(seq, 0, CFG)
    av = ds["series"]["angvel.left_elbow"]["values"]
    truth = np.gradient(gt["dancers"][0]["elbow_deg"], seq.timestamps)
    m = np.isfinite(av)
    assert np.corrcoef(av[m], truth[m])[0, 1] > 0.99


# ── trajectories & events ────────────────────────────────────────────────────

@pytest.mark.parametrize("noise", [0.0, 0.003])
def test_steps_and_taps_detected(noise):
    seq, gt = basic_couple(duration=12.0, noise=noise, seed=3)
    r = analyse_sequence(seq, include_series=False)
    for j in (0, 1):
        g = gt["dancers"][j]
        steps = [e["t"] for e in _events(r, j, "step")]
        taps = [e["t"] for e in _events(r, j, "tap")]
        gs = [s["t"] for s in g["steps"] if s["t"] < 11.9]
        gtp = [s["t"] for s in g["taps"] if s["t"] < 11.9]
        assert _hits(steps, gs) >= len(gs) - 1
        assert _hits(taps, gtp) >= len(gtp) - 1
        assert len(steps) <= len(gs) + 1  # no flood of false positives


def test_step_foot_and_direction():
    seq, gt = generate([Dancer(segments=[("basic", 1)])], duration=5)
    r = analyse_sequence(seq, include_series=False)
    steps = _events(r, 0, "step")
    first = steps[0]
    assert first["data"]["foot"] == "left"
    # facing camera: dancer's left is image right
    assert first["data"]["direction_image"] == "screen_right"
    assert first["kind"] == "measured"


def test_walk_trajectory_displacement():
    seq, _ = generate([Dancer(segments=[("pause", 0.5), ("walk", 2.0, 1.0)])], duration=4, scale_px=0.33)
    ds = kin.dancer_series(seq, 0, CFG)
    x = ds["series"]["centre.x"]["values"]
    # 1.0 m at 0.33 image units/m, divided by torso length (0.5 m * 0.33) → ~2 BU
    assert abs((x[-1] - x[0]) - 2.0) < 0.1


@pytest.mark.parametrize("direction", ["left", "right"])
def test_turn_detected_with_direction(direction):
    seq, gt = generate([Dancer(segments=[("pause", 1.0), ("turn", 1.2, direction), ("pause", 1.5)])], duration=5)
    r = analyse_sequence(seq, include_series=False)
    turns = _events(r, 0, "turn")
    assert len(turns) == 1
    t = turns[0]
    assert t["data"]["rotation_deg"] == 360
    assert t["data"]["direction"] == direction
    assert t["kind"] == "inferred"
    g = gt["dancers"][0]["turns"][0]
    assert g["t"] - 0.1 <= t["t"] <= t["t_end"] <= g["t_end"] + 0.1


def test_no_turn_for_side_on_dancer_swaying():
    seq, _ = generate([Dancer(yaw0=np.pi / 2, segments=[("basic", 2)])], duration=9, noise=0.003, seed=2)
    r = analyse_sequence(seq, include_series=False)
    assert _events(r, 0, "turn") == []


def test_weight_proxy_tracks_ground_truth():
    seq, gt = generate([Dancer(segments=[("basic", 2)])], duration=9)
    ds = kin.dancer_series(seq, 0, CFG)
    w = ds["series"]["weight.left_proxy"]["values"]
    truth = gt["dancers"][0]["weight_left"]
    m = np.isfinite(w)
    assert m.mean() > 0.5
    assert np.corrcoef(w[m], truth[m])[0, 1] > 0.8
    assert ds["series"]["weight.left_proxy"]["kind"] == "inferred"


def test_vertical_displacement_matches_bounce():
    seq, gt = generate([Dancer(knee_dip_m=0.05, segments=[])], duration=4)
    ds = kin.dancer_series(seq, 0, CFG)
    v = ds["series"]["vertical.hip"]["values"]
    truth = gt["dancers"][0]["pelvis_height_m"]
    assert np.corrcoef(v, truth)[0, 1] > 0.99


def test_hip_tilt_isolation_on_taps():
    seq, gt = generate([Dancer(segments=[("basic", 2)])], duration=9)
    ds = kin.dancer_series(seq, 0, CFG)
    tilt = ds["series"]["isolation.hip.tilt"]["values"]
    for tap in gt["dancers"][0]["taps"]:
        i = int(round(tap["t"] * 30))
        expected_sign = 1 if tap["foot"] == "left" else -1
        assert np.sign(tilt[i]) == expected_sign


def test_pause_detected():
    seq, gt = generate([Dancer(segments=[("basic", 1), ("pause", 2.0), ("basic", 1)])], duration=12)
    r = analyse_sequence(seq, include_series=False)
    pauses = _events(r, 0, "pause")
    g = gt["dancers"][0]["pauses"][0]
    assert any(p["t"] <= g["t"] + 0.6 and p["t_end"] >= g["t_end"] - 0.6 for p in pauses)
    assert any(any(x.startswith("pause") for x in e["data"]["reasons"]) for e in _events(r, 0, "segment_boundary"))


# ── body proportions & camera ────────────────────────────────────────────────

def test_step_length_invariant_to_body_size_and_zoom():
    lengths = []
    for hs, zoom in ((0.8, 0.25), (1.0, 0.33), (1.2, 0.45)):
        seq, _ = generate([Dancer(height_scale=hs, segments=[("basic", 2)])], duration=9, scale_px=zoom)
        r = analyse_sequence(seq, include_series=False)
        lengths.append(r["dancers"][0]["summary"]["step_length_leg_median"])
    assert max(lengths) - min(lengths) < 0.05


def test_non_square_aspect_handled():
    seq, _ = generate([Dancer(segments=[])], duration=3, aspect=16 / 9)
    pj = to_pose_json(seq)
    right = from_pose_json(pj, aspect=16 / 9)
    wrong = from_pose_json(pj)  # aspect unknown → x is squashed
    a_r = kin.dancer_series(right, 0, CFG)["series"]["angle.left_elbow"]["values"]
    a_w = kin.dancer_series(wrong, 0, CFG)["series"]["angle.left_elbow"]["values"]
    a_true = kin.dancer_series(seq, 0, CFG)["series"]["angle.left_elbow"]["values"]
    assert np.nanmax(np.abs(a_r - a_true)) < 0.5
    assert np.nanmax(np.abs(a_w - a_true)) > 2
    r = analyse(pj)
    assert "aspect_ratio_unknown_assumed_1" in r["quality"]["flags"]


# ── missing data, occlusion, identities ──────────────────────────────────────

def test_short_gaps_filled_long_gaps_kept_missing():
    seq, _ = generate([Dancer(segments=[("pause", 3)])], duration=3)
    seq.xy[30:33, 0, 9] = np.nan   # 0.1 s gap on left wrist
    seq.conf[30:33, 0, 9] = 0
    seq.xy[50:80, 0, 10] = np.nan  # 1 s gap on right wrist
    seq.conf[50:80, 0, 10] = 0
    filled, interp = fill_gaps(seq, 0.25)
    assert np.isfinite(filled.xy[30:33, 0, 9]).all() and interp[30:33, 0, 9].all()
    assert (filled.conf[30:33, 0, 9] < seq.conf[29, 0, 9]).all()
    assert np.isnan(filled.xy[50:80, 0, 10]).all()


def test_low_confidence_landmarks_are_gated():
    seq, _ = generate([Dancer(segments=[("pause", 2)])], duration=2)
    seq.conf[:, 0, 9] = 0.1
    s, _ = prepare(seq, CFG)
    assert np.isnan(s.xy[:, 0, 9]).all()


def test_dancer_missing_entirely_does_not_crash():
    seq, _ = basic_couple(duration=4)
    seq.xy[:, 1] = np.nan
    seq.conf[:, 1] = 0
    r = analyse_sequence(seq, include_series=True)
    assert r["dancers"][1]["summary"] == {}
    assert "dancer_visible_less_than_half_the_clip" in r["dancers"][1]["quality"]["flags"]


def test_feet_hidden_flags_steps_unavailable():
    seq, _ = generate([Dancer(segments=[("basic", 1)])], duration=5)
    seq.conf[:, 0, 15:17] = 0.05
    r = analyse_sequence(seq, include_series=False)
    d = r["dancers"][0]
    assert "feet_often_not_visible" in d["quality"]["flags"]
    assert d["quality"]["reliability"]["steps"] == "unavailable"


def test_identity_swap_is_repaired_by_retrack():
    seq, _ = basic_couple(duration=8, swap_ids_at=4.0)
    assert len(suspected_swaps(seq)) >= 1
    fixed, rep = retrack(seq)
    assert suspected_swaps(fixed) == []
    # dancer 0 is the lead (left of frame) for the whole clip
    from core.movement.normalise import body_centre
    assert (body_centre(fixed, 0)[:, 0] < body_centre(fixed, 1)[:, 0]).all()


def test_identity_kept_through_crossing_with_occlusion():
    # dancers walk past each other; the rear dancer disappears while overlapped,
    # and the stored IDs are swapped after the crossing (as a greedy tracker might)
    a = Dancer(x0=-1.0, z0=0.0, segments=[("pause", 1.0), ("walk", 3.0, 2.0)])
    b = Dancer(x0=1.0, z0=-1.0, height_scale=0.92, segments=[("pause", 1.0), ("walk", 3.0, -2.0)])
    seq, _ = generate([a, b], duration=5, occlude=[(1, 2.3, 2.8)], swap_ids_at=2.8, noise=0.002, seed=5)
    r = analyse_sequence(seq, include_series=False)
    out, _ = prepare(seq, merged_config(None))
    from core.movement.normalise import body_centre
    xa = body_centre(out, 0)[:, 0]
    assert xa[10] < xa[-10]  # dancer 0 kept moving right across the frame
    assert r["processing"]["retrack"]["suspected_swaps_after"] == 0


# ── timestamps ───────────────────────────────────────────────────────────────

def test_event_times_follow_timestamps_with_offset_and_sampling():
    seq, gt = generate([Dancer(segments=[("basic", 1)])], duration=5)
    pj = to_pose_json(seq)
    for f in pj["frames"]:
        f["timestamp_sec"] += 12.5  # clip starts mid-video
    keep = {"fps": pj["fps"], "frames": pj["frames"][::2]}  # pose service sampled every 2nd frame
    r = analyse(keep, aspect=seq.aspect)
    steps = [e["t"] - 12.5 for e in _events(r, 0, "step")]
    truth = [s["t"] for s in gt["dancers"][0]["steps"]]
    assert _hits(steps, truth, tol=1 / 15 + 0.05) >= len(truth) - 1
    assert "sampled_below_video_fps" in r["input"]["timestamps"]["issues"]


def test_duplicate_timestamps_flagged():
    seq, _ = generate([Dancer(segments=[("pause", 2)])], duration=2)
    seq.timestamps[10] = seq.timestamps[9]
    r = analyse_sequence(seq, include_series=False)
    assert "non_monotonic_or_duplicate_timestamps" in r["quality"]["flags"]


# ── smoothing ────────────────────────────────────────────────────────────────

def test_zero_phase_smoothing_has_no_lag_but_ema_does():
    ts = np.arange(0, 4, 1 / 30)
    x = np.exp(-0.5 * ((ts - 2.0) / 0.15) ** 2)[:, None]
    zp = zero_phase_smooth(x, np.ones(len(ts)), ts, 0.06)[:, 0]
    e = ema(x[:, 0], 0.3)
    assert abs(ts[np.argmax(zp)] - 2.0) < 1e-6
    assert ts[np.argmax(e)] - 2.0 >= 1 / 30


def test_one_euro_is_causal_and_reduces_noise():
    rng = np.random.default_rng(0)
    ts = np.arange(0, 4, 1 / 30)
    clean = np.where(ts < 2, 0.0, 1.0)            # hold, then a jump
    noisy = clean + rng.normal(0, 0.05, len(ts))
    out = causal_smooth(noisy[:, None], ts, min_cutoff=1.0, beta=0.5)[:, 0]
    still = (ts > 0.5) & (ts < 2)
    assert np.std(out[still]) < 0.6 * np.std(noisy[still])   # jitter reduced while still
    assert abs(out[ts > 3.0].mean() - 1.0) < 0.05             # follows the jump
    # causal: changing the future doesn't change the past
    noisy2 = noisy.copy()
    noisy2[60:] += 5
    out2 = causal_smooth(noisy2[:, None], ts, min_cutoff=1.0, beta=0.5)[:, 0]
    np.testing.assert_array_equal(out[:60], out2[:60])
    f = OneEuroFilter()
    f(0.0, np.array([0.0]))
    assert np.isnan(f(0.1, np.array([np.nan])))[0]


def test_raw_landmarks_not_modified():
    seq, _ = basic_couple(duration=3, noise=0.002)
    before = seq.xy.copy()
    analyse_sequence(seq)
    np.testing.assert_array_equal(np.isnan(before), np.isnan(seq.xy))
    np.testing.assert_array_equal(before[np.isfinite(before)], seq.xy[np.isfinite(seq.xy)])


# ── partner ──────────────────────────────────────────────────────────────────

def test_partner_sync_and_lag():
    lead = Dancer(x0=-0.45, yaw0=np.radians(50), segments=[("basic", 2)])
    follow = Dancer(x0=0.45, yaw0=np.radians(-50), start=0.7, segments=[("basic", 2)])
    seq, _ = generate([lead, follow], duration=10)
    r = analyse_sequence(seq, include_series=False)
    s = r["pairs"][0]["summary"]
    assert s["activity_correlation"] > 0.8
    assert abs(s["activity_lag_sec"] - 0.2) <= 0.05
    assert abs(s["step_timing_offset_ms_median"] - 200) <= 40
    assert 1.5 < s["distance_bu"]["median"] < 4


# ── confidence, quality, schema ──────────────────────────────────────────────

def test_metrics_carry_kind_unit_and_confidence():
    seq, _ = basic_couple(duration=3)
    r = analyse_sequence(seq)
    for name, m in r["dancers"][0]["series"].items():
        assert m["kind"] in ("measured", "derived", "inferred"), name
        assert m["unit"] and m["description"]
        assert len(m["values"]) == len(m["confidence"]) == len(r["timeline"]["t"])
    json.dumps(r, allow_nan=False)  # strictly valid JSON (no NaN)


def test_foot_orientation_only_with_foot_landmarks():
    seq17, _ = generate([Dancer(segments=[("pause", 2)])], duration=2)
    seq26, _ = generate([Dancer(segments=[("pause", 2)])], duration=2, layout="halpe26")
    r17 = analyse_sequence(seq17)
    r26 = analyse_sequence(seq26)
    assert "foot.left.orientation" not in r17["dancers"][0]["series"]
    assert "foot.orientation" in r17["dancers"][0]["unavailable"]
    assert "foot.left.orientation" in r26["dancers"][0]["series"]
    assert "no_foot_landmarks_heel_toe" in r17["quality"]["flags"]


def test_result_is_versioned_and_reproducible():
    seq, _ = basic_couple(duration=3)
    pj = to_pose_json(seq)
    a = analyse(pj, aspect=seq.aspect, include_series=False)
    b = analyse(pj, aspect=seq.aspect, include_series=False)
    assert a["schema"] == SCHEMA_VERSION
    assert a["config_hash"] == b["config_hash"] and a["input"]["pose_hash"] == b["input"]["pose_hash"]
    for r in (a, b):
        r["processing"].pop("analysis_ms")
    assert a == b
    c = analyse(pj, aspect=seq.aspect, config={"min_confidence": 0.5}, include_series=False)
    assert c["config_hash"] != a["config_hash"]


# ── backward compatibility with stored pose JSON ─────────────────────────────

def test_legacy_single_person_keypoints_frames():
    seq, _ = generate([Dancer(segments=[("pause", 2)])], duration=2)
    pj = to_pose_json(seq)
    legacy = {"fps": 30, "frames": [{"frame_num": f["frame_num"], "timestamp_sec": f["timestamp_sec"],
                                     "keypoints": f["keypoints"]} for f in pj["frames"]]}
    s = from_pose_json(legacy)
    assert s.n_persons == 1 and s.n_frames == len(pj["frames"])
    r = analyse(legacy)
    assert r["dancers"][0]["summary"]


def test_string_keypoints_and_labels_and_role_map():
    seq, _ = basic_couple(duration=2)
    pj = to_pose_json(seq)
    for f in pj["frames"]:
        for p in f["persons"]:
            p["keypoints"] = json.dumps(p["keypoints"])
            if p["person_id"] == 1:
                p["label"] = "follow"
    s = from_pose_json(pj)
    assert s.roles == [None, "follow"]
    r = analyse(pj, roles={"0": "lead"}, include_series=False)
    assert [d["role"] for d in r["dancers"]] == ["lead", "follow"]


def test_pose_json_roundtrip():
    seq, _ = basic_couple(duration=2, noise=0.001)
    back = from_pose_json(to_pose_json(seq), aspect=seq.aspect)
    np.testing.assert_allclose(back.xy, seq.xy, atol=2e-4)
    np.testing.assert_allclose(back.timestamps, seq.timestamps)


def test_default_config_unchanged_by_merge():
    snapshot = json.dumps(DEFAULT_CONFIG, sort_keys=True)
    merged_config({"step": {"speed_threshold": 9}})
    assert json.dumps(DEFAULT_CONFIG, sort_keys=True) == snapshot


# ── footwork classification, reliability, perspective (M1 follow-up) ─────────

def test_turn_foot_movements_become_pivots_not_steps():
    seq, gt = generate([Dancer(segments=[("basic", 1), ("turn", 1.2, "left"), ("basic", 1)])], duration=12,
                       noise=0.002, seed=4)
    r = analyse_sequence(seq, include_series=False)
    turn = _events(r, 0, "turn")[0]
    inside = [e for e in r["events"] if e["dancer"] == 0 and turn["t"] - 0.1 <= e["t"] <= turn["t_end"] + 0.1
              and e["type"] in ("step", "tap", "pivot")]
    assert inside and all(e["type"] == "pivot" for e in inside)
    steps = [e["t"] for e in _events(r, 0, "step")]
    truth = [s["t"] for s in gt["dancers"][0]["steps"]]
    assert _hits(steps, truth) == len(truth) and len(steps) == len(truth)


def test_double_turn_is_720_degrees():
    seq, _ = generate([Dancer(segments=[("pause", 1.0), ("turn", 1.8, "right", 2), ("pause", 1.5)])], duration=6)
    r = analyse_sequence(seq, include_series=False)
    turns = _events(r, 0, "turn")
    assert len(turns) == 1
    assert turns[0]["data"]["rotation_deg"] == 720 and turns[0]["data"]["full_turns"] == 2
    assert turns[0]["data"]["direction"] == "right"


def test_side_steps_travel_more_than_together_steps():
    seq, _ = generate([Dancer(segments=[("basic", 2)])], duration=9)
    r = analyse_sequence(seq, include_series=False)
    feet = [e for e in r["events"] if e["dancer"] == 0 and e["type"] in ("step", "tap")]
    # basic = (side, together, side, tap) x 4: hips travel on the side steps, much less on "together"
    groups = [feet[i:i + 4] for i in range(0, len(feet) - 3, 4)]
    assert len(groups) == 4
    for side1, together, side2, tap in groups:
        assert tap["type"] == "tap" and together["type"] == "step"
        assert side1["data"]["travelling"] and side2["data"]["travelling"]
        assert together["data"]["travel_bu"] < 0.5 * min(side1["data"]["travel_bu"], side2["data"]["travel_bu"])


def test_low_confidence_events_marked_unreliable():
    seq, _ = generate([Dancer(segments=[("basic", 1)])], duration=5)
    seq.conf[:, 0, 15:17] = 0.35  # ankles barely above the gate
    r = analyse_sequence(seq, include_series=False)
    feet = [e for e in r["events"] if e["type"] in ("step", "tap")]
    assert feet and all(e["reliable"] is False for e in feet)
    good = analyse_sequence(generate([Dancer(segments=[("basic", 1)])], duration=5)[0], include_series=False)
    assert all(e["reliable"] for e in good["events"] if e["type"] == "step")


def test_apparent_size_change_is_flagged():
    seq, _ = generate([Dancer(segments=[("basic", 1)])], duration=5)
    k = np.linspace(1.0, 1.8, seq.n_frames)[:, None, None, None]  # dancer approaches the camera
    c = np.nanmean(seq.xy, axis=(1, 2), keepdims=True)
    seq.xy = c + (seq.xy - c) * k
    r = analyse_sequence(seq, include_series=False)
    assert "dancer0_apparent_size_changes_over_clip" in r["quality"]["flags"]
    steady = analyse_sequence(generate([Dancer(segments=[("basic", 1)])], duration=5)[0], include_series=False)
    assert not any("apparent_size" in f for f in steady["quality"]["flags"])


def test_internal_keys_do_not_leak_into_result():
    seq, _ = basic_couple(duration=3)
    r = analyse_sequence(seq, include_series=False)
    assert "_swaps_after" not in r["processing"]


def test_turn_start_not_early_for_dancer_angled_to_camera():
    """Regression: a dancer resting at ±40° to the camera has |cos facing| < 0.85, which used to
    stretch every turn's start back by up to max_turn/2. Boundaries must follow actual rotation."""
    import numpy as np
    from core.movement.pipeline import analyse_sequence
    from core.movement.synthetic import Dancer, generate
    d = Dancer(yaw0=np.radians(-40), segments=[("basic", 1), ("turn", 1.2, "right"), ("basic", 1)])
    seq, gt = generate([d], duration=10)
    r = analyse_sequence(seq, include_series=False)
    turns = [e for e in r["events"] if e["type"] == "turn"]
    t_true = gt["dancers"][0]["turns"][0]["t"]
    assert len(turns) == 1 and abs(turns[0]["t"] - t_true) < 0.25
