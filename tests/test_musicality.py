"""Musicality: audio engine on synthetic bachata audio with known answers, dancer timing on
synthetic movement, and the API (ownership, caching, count correction). Offline."""

import json

import numpy as np
import pytest

from test_security import app, db, login, users, video  # noqa: F401  (fixtures)

from core.musicality import audio, synthetic
from core.musicality.timing import timing_report

SR = synthetic.SR


def _match(est, truth, tol=0.07):
    est = np.asarray(est)
    inner = [t for t in truth if est[0] - tol <= t <= est[-1] + tol]
    hits = sum(np.min(np.abs(est - t)) <= tol for t in inner)
    return hits, len(inner)


# ── Audio engine ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bpm", [104, 120, 128, 136, 150, 160])
def test_tempo_and_beats_on_synthetic_bachata(bpm):
    x, truth = synthetic.bachata_track(bpm=bpm, duration=40)
    r = audio.analyse_audio(x, SR)
    assert abs(r["bpm"] - bpm) / bpm < 0.02
    hits, n = _match(r["beats"], truth["beats"])
    assert hits / n >= 0.95
    errs = [r["beats"][int(np.argmin(np.abs(np.array(r["beats"]) - t)))] - t for t in truth["beats"][2:-2]]
    assert abs(np.median(errs)) < 0.015  # calibrated: within 15 ms


@pytest.mark.parametrize("bpm", [112, 128, 150])
def test_counts_breaks_and_sections(bpm):
    x, truth = synthetic.bachata_track(bpm=bpm, duration=45, breaks=[(40, 2)], loud_phrases=[6, 7])
    r = audio.analyse_audio(x, SR)
    est = np.array(r["beats"])
    ok = [r["counts"][int(np.argmin(np.abs(est - t)))] == c for t, c in zip(truth["beats"], truth["counts"])]
    assert np.mean(ok) >= 0.95
    assert len(r["breaks"]) == 1
    tb = truth["breaks"][0]
    assert abs(r["breaks"][0]["start"] - tb["start"]) < 0.07 and abs(r["breaks"][0]["end"] - tb["end"]) < 0.07
    kinds = [s["kind"] for s in r["sections"]]
    assert "break" in kinds and "mambo" in kinds
    mambo = next(s for s in r["sections"] if s["kind"] == "mambo")
    loud_start = truth["beats"][48]
    assert abs(mambo["start"] - loud_start) < 2.5  # within about one bar


def test_uniform_song_is_not_split_into_invented_sections():
    x, _ = synthetic.bachata_track(bpm=124, duration=40)
    r = audio.analyse_audio(x, SR)
    assert {s["kind"] for s in r["sections"]} <= {"derecho", "intro", "outro"}
    assert r["breaks"] == []


def test_resampling_from_other_rates():
    x, truth = synthetic.bachata_track(bpm=128, duration=30, sr=22050)
    r = audio.analyse_audio(x, 22050)
    assert abs(r["bpm"] - 128) < 2.5


@pytest.mark.parametrize("pcm,msg", [(np.zeros(SR * 3, np.float32), "too short"), (np.zeros(SR * 20, np.float32), "silent")])
def test_rejects_unusable_audio(pcm, msg):
    with pytest.raises(ValueError, match=msg):
        audio.analyse_audio(pcm, SR)


def test_count_correction():
    assert audio.counts_for(10, 2) == [7, 8, 1, 2, 3, 4, 5, 6, 7, 8]
    assert audio.counts_for(4, 0, 3) == [6, 7, 8, 1]
    comp = audio.compact({"beats": [0.5, 1.0, 1.5], "one_index": 0}, count_offset=1)
    assert comp["counts"] == [8, 1, 2]


def test_result_is_json_serialisable():
    x, _ = synthetic.bachata_track(bpm=130, duration=20)
    json.dumps(audio.analyse_audio(x, SR), allow_nan=False)


# ── Dancer timing ────────────────────────────────────────────────────────────

def _movement_and_grid(shift=0.0, bpm=125.0):
    from core.movement.pipeline import analyse
    from core.movement.schema import to_pose_json
    from core.movement.synthetic import basic_couple
    seq, truth = basic_couple(duration=10, bpm=bpm)
    result = analyse(to_pose_json(seq), aspect=seq.aspect, include_series=True)
    beat = 60.0 / bpm
    start = 0.0  # Dancer.start default
    beats = [round(start + k * beat - shift, 4) for k in range(1, int(10 / beat))]
    grid = {"bpm": bpm, "beats": beats, "counts": audio.counts_for(len(beats), 0),
            "sections": [{"start": 0, "end": 10, "kind": "derecho", "label": "Derecho"}], "breaks": []}
    return result, grid


def test_timing_on_the_beat():
    result, grid = _movement_and_grid()
    rep = timing_report(result, grid)
    d = rep["dancers"][0]
    assert d["available"] and d["steps"] >= 8
    assert abs(d["median_offset_ms"]) < 60
    assert d["on_beat_ratio"] >= 0.6
    assert 0 <= d["score"] <= 100


def test_timing_detects_late_dancer():
    on, grid = _movement_and_grid()
    late, grid_early = _movement_and_grid(shift=0.12)  # music 120 ms earlier → dancer late
    a = timing_report(on, grid)["dancers"][0]["median_offset_ms"]
    b = timing_report(late, grid_early)["dancers"][0]["median_offset_ms"]
    assert b - a == pytest.approx(120, abs=25)
    assert "late" in timing_report(late, grid_early)["dancers"][0]["verdict"]


def test_timing_unavailable_without_enough_beats():
    result, grid = _movement_and_grid()
    grid["beats"], grid["counts"] = grid["beats"][:3], grid["counts"][:3]
    assert timing_report(result, grid)["dancers"][0]["available"] is False


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def song_bytes():
    x, _ = synthetic.bachata_track(bpm=128, duration=20)
    return synthetic.to_int16_bytes(x)


def _post(client, data, **params):
    q = "&".join(f"{k}={v}" for k, v in {"sr": SR, **params}.items())
    return client.post(f"/api/musicality/analyse?{q}", data=data, content_type="application/octet-stream")


def test_analyse_for_video_and_reuse_cache(app, users, video, song_bytes):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    r = _post(c, song_bytes, video_id=video["id"])
    assert r.status_code == 201
    body = r.get_json()
    assert abs(body["bpm"] - 128) < 2 and body["video_id"] == video["id"] and body["served_from_cache"] is False
    again = _post(c, song_bytes, video_id=video["id"]).get_json()
    assert again["served_from_cache"] is True and again["id"] == body["id"]
    compact = c.get(f"/api/videos/{video['id']}/musicality?compact=1").get_json()
    assert compact["beats"] and len(compact["counts"]) == len(compact["beats"])
    assert [s["id"] for s in c.get("/api/musicality/songs").get_json()["songs"]] == [body["id"]]


def test_analysis_never_stores_audio(app, db, users, video, song_bytes):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    _post(c, song_bytes, video_id=video["id"])
    (row,) = db.t("bachata.audio_analyses").values()
    stored = json.dumps(row, default=str)
    assert len(stored) < len(song_bytes) / 4
    assert "pcm" not in json.loads(row["result"])


def test_other_users_cannot_analyse_or_read(app, users, video, song_bytes):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    sid = _post(c, song_bytes, video_id=video["id"]).get_json()["id"]
    login(c, users["bob"])
    assert _post(c, song_bytes, video_id=video["id"]).status_code == 404
    assert c.get(f"/api/videos/{video['id']}/musicality").status_code == 404
    assert c.get(f"/api/musicality/{sid}").status_code == 404
    assert c.patch(f"/api/musicality/{sid}", json={"title": "x"}).status_code == 404
    assert c.delete(f"/api/musicality/{sid}").status_code == 404
    assert c.get("/api/musicality/songs").get_json()["songs"] == []


def test_set_beat_as_one(app, users, video, song_bytes):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    body = _post(c, song_bytes, video_id=video["id"]).get_json()
    r = c.patch(f"/api/musicality/{body['id']}", json={"one_beat_index": 5})
    assert r.status_code == 200
    assert r.get_json()["result"]["counts"][5] == 1
    assert c.get(f"/api/videos/{video['id']}/musicality?compact=1").get_json()["counts"][5] == 1
    assert c.patch(f"/api/musicality/{body['id']}", json={"one_beat_index": 10_000}).status_code == 400


def test_local_file_analysis_without_video(app, users, song_bytes):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    r = _post(c, song_bytes, title="My song")
    assert r.status_code == 201 and r.get_json()["video_id"] is None and r.get_json()["title"] == "My song"


def test_rejects_short_audio(app, users):  # noqa: F811
    c = app.test_client()
    login(c, users["alice"])
    assert _post(c, b"\x00\x01" * 1000).status_code == 400


def test_timing_endpoint(app, users, video, song_bytes, monkeypatch):  # noqa: F811
    import backend.routers.movement as mv
    result, _ = _movement_and_grid()
    monkeypatch.setattr(mv, "movement_for_video", lambda v, aspect=None: (result, True))
    c = app.test_client()
    login(c, users["alice"])
    assert c.get(f"/api/videos/{video['id']}/timing").status_code == 404  # no song yet
    _post(c, song_bytes, video_id=video["id"])
    r = c.get(f"/api/videos/{video['id']}/timing")
    assert r.status_code == 200 and len(r.get_json()["dancers"]) == 2


def test_musicality_songs_api_requires_login(app, users):  # noqa: F811
    # The /musicality page is a React route now; its song list API is per-user and behind the login.
    c = app.test_client()
    assert c.get("/api/musicality/songs").status_code == 401
    login(c, users["alice"])
    r = c.get("/api/musicality/songs")
    assert r.status_code == 200 and r.get_json()["songs"] == []
