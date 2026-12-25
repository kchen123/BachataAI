"""Browser smoke test of every PASO page and main workflow, the way a dancer uses them.

    venv/Scripts/python scripts/founder_smoke_test.py            (or: paso_local.bat --smoke-test)

Starts a THROWAWAY copy of the local founder build (its own temporary data folder, port 5059),
drives Chromium through Studio, Compare, Musicality, Coach, Repertoire, Arena, Pulse, Progress
and Academy, checks every page for JavaScript errors and clipped panels, then deletes the
throwaway data. Your saved local data is never touched. Needs: pip install -r requirements-dev.txt
and `venv/Scripts/python -m playwright install chromium` once.
Exit code 0 = all checks passed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PORT = int(os.environ.get("PASO_SMOKE_PORT", 5059))
B = f"http://127.0.0.1:{PORT}"
RESULTS: list[tuple[str, bool, str]] = []
# Expected, harmless responses: songs not analysed yet (the player offers "Analyse song")
# and the deliberate unsafe-link rejection in the Pulse check.
EXPECTED = ("/musicality?compact=1", "POST /api/admin/pulse/items")


def step(name, ok, info=""):
    RESULTS.append((name, bool(ok), str(info)[:200]))
    print(("  PASS  " if ok else "  FAIL  ") + name + (f"   [{str(info)[:160]}]" if info != "" and not ok else ""), flush=True)


def make_assets(d: Path) -> tuple[Path, Path]:
    from core.local_lab.demo import build_demo_files
    from core.musicality import synthetic
    video, _, _, _ = build_demo_files(d)
    clip = d / "my_practice_clip.webm"
    shutil.copyfile(video, clip)
    x, _ = synthetic.bachata_track(bpm=124, duration=40, start=0.5)
    song = d / "practice_song_124bpm.wav"
    with wave.open(str(song), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(synthetic.SR); w.writeframes(synthetic.to_int16_bytes(x))
    return clip, song


def wait_up(proc, timeout=180):
    t = time.time()
    while time.time() - t < timeout:
        if proc.poll() is not None:
            raise RuntimeError("the test server exited early")
        try:
            urllib.request.urlopen(B + "/studio", timeout=2)
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError("the test server did not start")


def run_checks(clip: Path, song: Path):
    from playwright.sync_api import sync_playwright

    errors: list[str] = []

    def page(ctx):
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(f"{pg.url.replace(B, '')}: JS error: {e}"))
        pg.on("console", lambda m: errors.append(f"{pg.url.replace(B, '')}: console: {m.text}") if m.type == "error" else None)
        pg.on("response", lambda r: errors.append(f"HTTP {r.status} {r.request.method} {r.url.replace(B, '')}") if r.status >= 400 else None)
        pg.on("dialog", lambda d: d.accept("Test") if d.type == "prompt" else d.accept())
        return pg

    def api(pg, path, method="GET", body=None):
        return pg.evaluate("""async ([p, m, b]) => { const r = await fetch(p, {method: m, headers: {'Content-Type': 'application/json'},
            body: b ? JSON.stringify(b) : undefined}); let j = null; try { j = await r.json(); } catch (e) {} return {status: r.status, json: j}; }""",
                           [path, method, body])

    def text(pg, sel):
        return pg.inner_text(sel) if pg.query_selector(sel) else ""

    with sync_playwright() as p:
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        ctx = b.new_context(viewport={"width": 1366, "height": 860})
        pg = page(ctx)
        vids = lambda: {v["title"]: v["id"] for v in api(pg, "/api/studio/library")["json"]["videos"]}  # noqa: E731

        print("\nStudio")
        pg.goto(B + "/studio", wait_until="networkidle")
        pg.click(".file-card[data-type=folder]"); pg.wait_for_load_state("networkidle")
        step("open the SYNTHETIC DEMO folder", "/folder/" in pg.url)
        take1 = vids()["SYNTHETIC DEMO couple (take 1)"]
        pg.click(f".file-card[data-type=video][data-id='{take1}']")
        pg.wait_for_function("document.getElementById('videoPlayer').readyState >= 2", timeout=15000)
        step("video plays", True)
        step("Studio Pro bar", pg.wait_for_selector(".sp-bar", timeout=5000) is not None)
        pg.evaluate("document.getElementById('videoPlayer').pause()")
        t0 = pg.evaluate("document.getElementById('videoPlayer').currentTime")
        pg.click("[data-sp=fwd]"); pg.wait_for_timeout(300)
        step("frame step", pg.evaluate("document.getElementById('videoPlayer').currentTime") > t0)
        pg.select_option("#spSpeed", "0.5")
        step("slow motion 0.5x", pg.evaluate("document.getElementById('videoPlayer').playbackRate") == 0.5)
        pg.evaluate("document.getElementById('videoPlayer').currentTime = 2"); pg.wait_for_timeout(200); pg.click("[data-sp=a]")
        pg.evaluate("document.getElementById('videoPlayer').currentTime = 4"); pg.wait_for_timeout(200); pg.click("[data-sp=b]")
        pg.click("[data-sp=loop]")
        step("A–B loop", (pg.evaluate("StudioPlayer.context()") or {}).get("range") == {"a": 2, "b": 4})
        pg.click("[data-sp=mirror]"); step("mirror", pg.evaluate("!!document.querySelector('.sp-mirror')")); pg.click("[data-sp=mirror]")
        pg.wait_for_timeout(1200)
        step("count overlay from the analysed song", pg.evaluate("!!document.querySelector('.sp-count')"))
        pg.click("[data-sp=click]"); pg.wait_for_timeout(300); pg.click("[data-sp=click]")
        pg.click("[data-sp=note]"); pg.fill("#spNoteInput", "Smoke test note"); pg.keyboard.press("Enter"); pg.wait_for_timeout(800)
        step("add a note marker", "Smoke test note" in str(api(pg, f"/api/videos/{take1}/markers")["json"]))
        pg.click("[data-sp=tag]"); pg.wait_for_selector("#spTagSelect:not(.px-hidden)", timeout=5000)
        pg.select_option("#spTagSelect", "move.right_turn_follow"); pg.click("#spTagSave"); pg.wait_for_timeout(800)
        step("tag a move into My Repertoire", "right_turn" in str(api(pg, f"/api/repertoire/videos/{take1}/tags")["json"]))
        if not pg.is_checked("#poseToggle"):
            pg.check("#poseToggle")
        pg.wait_for_timeout(1500)
        pg.click(".metrics-tab:has-text('Movement')"); pg.wait_for_timeout(2500)
        step("Movement tab", "intensity" in text(pg, "#metricsPanel").lower())
        pg.goto(B + "/studio", wait_until="networkidle")
        pg.click("text=+ Video"); pg.set_input_files("#uploadFile", str(clip))
        t = time.time()
        while time.time() - t < 30 and "my_practice_clip" not in vids():
            pg.wait_for_timeout(500)
        up = vids().get("my_practice_clip")
        step("upload a video from this computer", up)
        if up:
            r = api(pg, f"/api/videos/{up}/analyze", "POST", {"max_persons": 2})
            step("start local pose analysis", r["status"] == 202, r)
            prog, t = {}, time.time()
            while time.time() - t < 240:
                prog = api(pg, f"/api/videos/{up}/progress")["json"]
                if prog.get("status") in ("done", "error"):
                    break
                pg.wait_for_timeout(1500)
            step("local pose analysis finishes", prog.get("status") == "done", prog)

        print("\nCompare")
        take2 = vids()["SYNTHETIC DEMO couple (take 2)"]
        pg.goto(B + f"/studio/compare?a={take1}&b={take2}", wait_until="networkidle")
        pg.wait_for_function("document.getElementById('vidA').readyState >= 2 && document.getElementById('vidB').readyState >= 2", timeout=15000)
        pg.click("[onclick='Cmp.toggle()']"); pg.wait_for_timeout(1000); pg.click("[onclick='Cmp.toggle()']")
        ta, tb = pg.evaluate("[document.getElementById('vidA').currentTime, document.getElementById('vidB').currentTime]")
        step("synced playback", ta > 0 and abs(ta - tb) < 0.25, f"{ta:.2f}/{tb:.2f}")
        pg.click("[onclick=\"Cmp.layout('overlay')\"]")
        step("ghost overlay", pg.evaluate("document.getElementById('stage').classList.contains('overlay')"))
        pg.click("[onclick='Cmp.alignBeats()']"); pg.wait_for_timeout(1000)
        step("align on beat 1", "need" not in text(pg, "#cmpMsg").lower(), text(pg, "#cmpMsg"))
        pg.click("[onclick='Cmp.metrics()']"); pg.wait_for_timeout(3000)
        step("movement comparison", "DTW" in text(pg, "#metricsOut"))

        print("\nMusicality")
        pg.goto(B + "/musicality", wait_until="networkidle")
        pg.set_input_files("#anFile", str(song)); pg.click("[onclick='Mus.analyseFile()']")
        pg.wait_for_function("document.getElementById('songTable').innerText.includes('practice_song_124bpm')", timeout=90000)
        s = [x for x in api(pg, "/api/musicality/songs")["json"]["songs"] if "practice_song" in (x.get("title") or "")]
        step("analyse a music file: tempo", s and abs(s[0]["bpm"] - 124) < 2.5, s and s[0]["bpm"])
        pg.click("text=practice_song_124bpm"); pg.wait_for_timeout(1000)
        pg.click("[onclick='Mus.play()']"); pg.wait_for_timeout(1500)
        step("play with live count", text(pg, "#dCount").strip() != ""); pg.click("[onclick='Mus.play()']")
        pg.click("[onclick='Mus.setOne()']"); pg.wait_for_timeout(500)
        pg.click("text=SYNTHETIC DEMO rhythm (130 BPM)"); pg.wait_for_timeout(800)
        pg.click("[onclick='Mus.timing()']"); pg.wait_for_timeout(3000)
        step("dancer timing report", "ms" in text(pg, "#timingBox"))
        pg.click("[onclick=\"Mus.tab('trainer', this)\"]"); pg.click("[onclick='Mus.trainer()']"); pg.wait_for_timeout(2000)
        step("rhythm trainer", text(pg, "#tCount").strip() != ""); pg.click("[onclick='Mus.trainer()']")
        pg.click("[onclick=\"Mus.tab('learn', this)\"]"); pg.wait_for_timeout(800)
        step("learn tab", len(text(pg, "#learnBody")) > 100)

        print("\nCoach")
        pg.goto(B + "/coach", wait_until="networkidle")
        step("offline coach (no paid AI)", "Offline" in text(pg, "#provider"))
        pg.select_option("#repVideo", str(take1)); pg.click("[onclick='Coach.report()']")
        pg.wait_for_function("document.getElementById('report').innerText.length > 200", timeout=60000)
        step("coach report", "drill" in text(pg, "#report").lower())
        pg.click("#tabAsk"); pg.select_option("#askVideo", str(take1)); pg.click("[onclick='Coach.newThread()']"); pg.wait_for_timeout(1000)
        pg.fill("#askText", "Am I on the beat?"); pg.click("[onclick='Coach.send()']"); pg.wait_for_timeout(2500)
        step("coach answers from my analysis", "ms" in text(pg, "#chat").split("Am I on the beat?")[-1])
        pg.goto(B + f"/coach?video={take1}&t=3.5", wait_until="networkidle"); pg.wait_for_timeout(2000)
        step("Studio 'Ask Coach' link", pg.is_visible("#panel-ask"))
        pg.click("[onclick=\"Coach.tab('kb', this)\"]"); pg.fill("#kbQ", "hip roll"); pg.click("[onclick='Coach.kbSearch()']"); pg.wait_for_timeout(800)
        step("knowledge search", "hip" in text(pg, "#kbTable").lower())

        print("\nRepertoire")
        pg.goto(B + "/repertoire", wait_until="networkidle"); pg.wait_for_timeout(800)
        step("library shows the Studio tag", "Right turn" in text(pg, "#libList"))
        pg.fill("#customName", "Smoke combo"); pg.click("[onclick='Rep.addCustom()']"); pg.wait_for_timeout(800)
        step("add a custom move", "Smoke combo" in text(pg, "#libList"))
        rv = pg.query_selector("#libList [onclick*=\"Rep.review(\"]")
        if rv:
            rv.click(); pg.wait_for_timeout(600)
        step("review a move", rv is not None)
        pg.click("[onclick=\"Rep.tab('tag', this)\"]"); pg.select_option("#tVideo", str(take1)); pg.wait_for_timeout(2500)
        step("move suggestions", "Suggestions are guesses" in text(pg, "#suggList"))
        pg.evaluate("document.getElementById('tPlayer').currentTime = 5"); pg.wait_for_timeout(300); pg.click("[onclick=\"Rep.mark('a')\"]")
        pg.evaluate("document.getElementById('tPlayer').currentTime = 7"); pg.wait_for_timeout(300); pg.click("[onclick=\"Rep.mark('b')\"]")
        pg.click("[onclick='Rep.findVariations()']"); pg.wait_for_timeout(5000)
        step("find variations in my other videos", "similar" in text(pg, "#varList").lower(), text(pg, "#varList"))

        print("\nArena")
        pg.goto(B + "/arena", wait_until="networkidle")
        pg.fill("#newTitle", "Smoke practice"); pg.click("[onclick=\"Arena.newSession('jnj_practice')\"]"); pg.wait_for_timeout(1000)
        pg.click("#drawBtn"); pg.wait_for_timeout(1200)
        pk = pg.query_selector("#roundsBox [onclick^='Arena.pick']")
        if pk:
            pk.click(); pg.wait_for_timeout(800)
        step("draw a Jack & Jill round", pg.is_visible("#runBox"))
        pg.click("#startBtn"); pg.wait_for_timeout(6500)
        step("countdown and live count", text(pg, "#bigCount").strip() not in ("", "–")); pg.click("[onclick='Arena.stop()']")
        pg.select_option("#runVideo", str(take1)); pg.click("[onclick='Arena.score()']"); pg.wait_for_timeout(5000)
        step("judge-style practice score", "Timing" in text(pg, "#rubricBox"))
        pg.click("[onclick=\"Arena.tab('comp', this)\"]"); pg.fill("#compName", "Smoke Open"); pg.fill("#compDate", "2027-03-20")
        pg.click("[onclick=\"Arena.newSession('competition')\"]"); pg.wait_for_timeout(1200)
        op = pg.query_selector("#compList [onclick^='Arena.openPlan']")
        if op:
            op.click(); pg.wait_for_timeout(1200)
        step("competition plan", "Week" in text(pg, "#planBox"))

        print("\nPulse")
        pg.goto(B + "/pulse", wait_until="networkidle")
        pg.click("[onclick=\"Pulse.tab('admin', this)\"]")
        pg.select_option("#fKind", "event"); pg.fill("#fTitleIn", "Smoke social"); pg.fill("#fUrl", "https://example.com/e")
        pg.fill("#fDate", "2027-01-14"); pg.click("[onclick='Pulse.saveItem()']"); pg.wait_for_timeout(800)
        step("add an event (founder)", "Smoke social" in text(pg, "#aTable"))
        pg.fill("#fTitleIn", "Bad"); pg.fill("#fUrl", "javascript:alert(1)"); pg.click("[onclick='Pulse.saveItem()']"); pg.wait_for_timeout(600)
        step("unsafe link rejected", "http" in text(pg, "#fMsg")); pg.click("[onclick='Pulse.resetForm()']")
        pg.click("[onclick=\"Pulse.tab('events', this)\"]"); pg.wait_for_timeout(800)
        sv = pg.query_selector("#list [onclick^='Pulse.toggleSave']")
        if sv:
            sv.click(); pg.wait_for_timeout(600)
        step("upcoming events and save", "Smoke social" in text(pg, "#list") and sv is not None)
        pg.click("[onclick=\"Pulse.tab('scene', this)\"]"); pg.wait_for_timeout(800)
        step("your scene", "BPM" in text(pg, "#panel-scene").upper())

        print("\nProgress")
        pg.goto(B + "/progress", wait_until="networkidle")
        pg.click("#syncBtn"); pg.wait_for_function("document.getElementById('syncMsg').innerText.length > 5", timeout=180000)
        step("sync my videos", "analysed videos" in text(pg, "#syncMsg"), text(pg, "#syncMsg"))
        step("latest skill profile", len(text(pg, "#latest")) > 40)
        pg.click("[onclick=\"Prog.tab('practice', this)\"]"); pg.fill("#pMin", "30"); pg.select_option("#pFocus", "Timing")
        pg.click("[onclick='Prog.logPractice()']"); pg.wait_for_timeout(800)
        step("log practice", "30" in text(pg, "#pTable"))
        pg.click("[onclick=\"Prog.tab('goals', this)\"]"); pg.select_option("#gSkill", "timing"); pg.fill("#gTarget", "80")
        pg.click("[onclick='Prog.addGoal()']"); pg.wait_for_timeout(800)
        step("set a goal", "iming" in text(pg, "#goals"))

        print("\nAcademy")
        pg.goto(B + "/academy", wait_until="networkidle")
        pg.click("#courseList [onclick^=\"Acad.open('bachata-foundations')\"]"); pg.wait_for_timeout(800); pg.click("#enrolBtn"); pg.wait_for_timeout(800)
        step("enrol", "%" in text(pg, "#courseLabel"))
        pg.click("#modules [onclick=\"Acad.lesson('hear-the-beat')\"]"); pg.wait_for_timeout(800)
        pg.click("#drills [onclick^='Acad.selfcheck']"); pg.wait_for_timeout(800); pg.click("#completeBtn"); pg.wait_for_timeout(800)
        step("self-check and complete lesson 1", "unlocked" in text(pg, "#lessonMsg").lower() or "completed" in text(pg, "#lessonMsg").lower(), text(pg, "#lessonMsg"))
        pg.click("[onclick=\"Acad.tab('course')\"]"); pg.wait_for_timeout(500)
        pg.click("#modules [onclick=\"Acad.lesson('side-basic')\"]"); pg.wait_for_timeout(800)
        sel = pg.query_selector("#drills select:not([id^='mode'])")
        if sel:
            sel.select_option(str(take1))
        pg.click("#drills [onclick^='Acad.submit'] >> nth=0"); pg.wait_for_timeout(5000)
        step("grade a drill from my video", any(w in text(pg, "#drills").lower() for w in ("passed", "not passed", "incomplete")))

        print("\nAll pages: JavaScript errors and clipped panels")
        clip_js = """() => [...document.querySelectorAll('.admin-section, .px-card, .admin-stat-card')].filter(e => e.offsetParent)
            .filter(e => getComputedStyle(e).overflow.includes('hidden') && e.scrollHeight > e.clientHeight + 3).map(e => e.id || e.className)"""
        for path in ["/studio", "/musicality", "/coach", "/repertoire", "/arena", "/pulse", "/progress", "/academy", "/testing", "/control"]:
            q = page(ctx); q.goto(B + path, wait_until="networkidle"); q.wait_for_timeout(600)
            clipped = []
            for i in range(len(q.query_selector_all(".control-tab"))):
                tab = q.query_selector_all(".control-tab")[i]
                if tab.is_visible() and tab.is_enabled():
                    tab.click(); q.wait_for_timeout(400)
                    clipped += q.evaluate(clip_js)
            step(f"{path} renders without clipped panels", not clipped, clipped)
            q.close()
        b.close()

    real = [e for e in dict.fromkeys(errors) if not any(x in e for x in EXPECTED) and "Failed to load resource" not in e]
    step("no JavaScript errors or failed requests", not real, "; ".join(real[:5]))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="paso_smoke_"))
    proc, crashed = None, None
    try:
        clip, song = make_assets(tmp / "assets")
        env = dict(os.environ, PASO_LLM_PROVIDER="offline")
        log = open(tmp / "server.log", "w")
        proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "paso_local.py"), "--no-browser", "--port", str(PORT),
                                 "--data-dir", str(tmp / "data")], cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
        print(f"Starting a throwaway PASO on {B} (data in {tmp}) ...")
        wait_up(proc)
        try:
            run_checks(clip, song)
        except Exception as e:  # a check could not run at all
            crashed = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            step("smoke test ran to the end", False, crashed)
    finally:
        if proc and proc.poll() is not None:
            step("local server stayed up", False, f"server exited with code {proc.returncode}; see {tmp / 'server.log'}")
        if proc:
            proc.terminate()
            try:
                proc.wait(10)
            except Exception:
                proc.kill()
        failed = [r for r in RESULTS if not r[1]]
        log.close() if "log" in locals() else None
        print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed.")
        for name, _, info in failed:
            print(f"  FAILED: {name}  {info}")
        if failed and (tmp / "server.log").exists():
            dst = ROOT / ".offline_lab" / "smoke_server_last.log"
            dst.parent.mkdir(exist_ok=True)
            shutil.copyfile(tmp / "server.log", dst)
            print(f"  Server log kept at {dst}")
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failed or not RESULTS else 0)


if __name__ == "__main__":
    main()
