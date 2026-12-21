"""Optional UI regression check. Runs its own disposable local demonstration."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def exercise(base, pin):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), args=["--disable-gpu"])
        context = b.new_context(viewport={"width": 1280, "height": 890})
        errors = []

        def visit(path):
            page = context.new_page()
            page.set_default_timeout(4500)
            page.on("dialog", lambda d: d.accept())
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "response",
                lambda r: (
                    print("HTTP issue", r.status, r.url.split("/")[3:5])
                    if r.status >= 400
                    else None
                ),
            )
            page.goto(base + path)
            return page

        c = visit("/?mode=simulated&location=mumbai")
        expect(c.locator("#risk")).to_contain_text("Severe")
        for ident in ("volTab", "coordTab", "watchTab", "watchClock", "alarms"):
            expect(c.locator("#" + ident)).to_be_visible()
        for lang in ["mr", "hi", "en"]:
            c.select_option("#language", lang)
            expect(c.locator(".action")).to_have_count(3)
        for role in ["commuter", "elderly", "farmer", "resident"]:
            c.select_option("#roleSelect", role)
            expect(c.locator(".action")).to_have_count(3)
        for name in ["atlas", "resources", "why", "inbox", "prefs"]:
            c.click("[data-open=" + name + "]")
            c.click("#sheet [data-close]")
        for loc, check in [
            ("delhi", "Fog"),
            ("nashik", "Clear night"),
            ("pune", "Clear skies"),
            ("jalgaon", "Thunderstorm"),
            ("nagpur", "Hot"),
            ("dhule", "Mostly"),
            ("sambhajinagar", "Cloudy"),
            ("mumbai", "Rain"),
        ]:
            c.select_option("#locationSelect", loc)
            expect(c.locator("#condition")).to_contain_text(check)
        print("Pass: 3 languages, 4 roles, 5 panels, 8 cities")
        c.click("[data-report=water_logging]")
        expect(c.locator("#reportStatus")).to_contain_text("Report sent")
        assert not c.locator("#helpModal").is_visible()
        c.click("#btnImSafe")
        expect(c.locator("#checkinStatus")).to_contain_text("recorded")
        c.click("#openHelpBtn")
        assert c.locator("#call112Btn").get_attribute("href") is None
        c.click("[data-need=water]")
        expect(c.locator("#helpResultBanner")).to_contain_text("#1")
        c.fill("input[name=landmark]", "Practice hall")
        c.fill("input[name=contact]", "+12025550123")
        c.click("#helpDetailsForm button")
        expect(c.locator("#detailsStatus")).to_contain_text("added")
        rid = c.evaluate("read('requests',[])[0].id")
        assert context.request.patch(
            base + "/api/help-requests/1/details",
            data={"client_request_id": rid, "latitude": 19.076, "longitude": 72.8777},
        ).ok
        c.click("#helpModal [data-close]")
        print("Pass: independent report, check-in, one help request, follow-up")
        v = visit("/volunteer")
        v.fill("#volName", "Training Volunteer")
        v.fill("#volPhone", "0000000000")
        v.check("[name=skill][value=water]")
        v.check("#volConsent")
        v.click("#volRegBtn")
        expect(v.locator("#volRegStatus")).to_contain_text("received")
        op = visit("/coordinator?tab=watch")
        op.fill("#pinInput", pin)
        op.click("#savePinBtn")

        expect(op.locator("#pageTitle")).to_contain_text("Watch Agent")
        expect(op.locator("#runWatchBtn")).to_be_visible()

        def go(page):
            op.click("nav [data-page=" + page + "]")

        go("alerts")
        op.locator("#pendingList article").filter(has_text="Mumbai").locator(
            "[data-do=approve]"
        ).click()
        expect(op.locator("#published")).to_contain_text("Mumbai")
        c.click("#refreshLiveBtn")
        expect(c.locator("#verificationBanner")).to_contain_text("Reviewed")
        go("reports")
        op.click("[data-do=confirm]")
        expect(op.locator("#reportsTableBody")).to_contain_text("verified")
        go("volunteers")
        op.click("[data-do=verify]")
        link = op.locator("#volunteersTableBody a").first
        expect(link).to_be_visible()
        route = link.get_attribute("href").removeprefix(base)
        go("requests")
        sel = op.locator("#helpTableBody select")
        val = sel.locator("option").filter(has_text="Training Volunteer").get_attribute("value")
        sel.select_option(val)
        op.click("[data-do=assign]")
        expect(op.locator("#helpTableBody")).to_contain_text("Assigned to")
        task = visit("/volunteer")
        task.click(".privateLogin summary")
        task.fill("#privateLink", base + route)
        task.click("#openAssignment button")
        expect(task.locator("[data-answer=accept]")).to_be_visible()
        assert "Practice hall" not in task.inner_text("body")
        assert task.locator(".contactActions").count() == 0
        task.click("[data-answer=accept]")
        expect(task.locator("#tasksList")).to_contain_text("Practice hall")
        assert task.locator("a[data-outbound=phone]").get_attribute("href") == "tel:+12025550123"
        assert "mlat=19.076&mlon=72.8777" in task.locator("a[data-outbound=map]").get_attribute(
            "href"
        )
        task.click("[data-answer=resolve]")
        expect(task.locator("#response")).to_contain_text("resolved")
        c.click("#refreshLiveBtn")
        expect(c.locator("#requestList")).to_contain_text("Resolved")
        print(
            "Pass: coordinator approval, report verification, volunteer onboarding, assignment, acceptance, resolution"
        )
        go("resources")
        op.fill("#resourceName", "Practice hall")
        op.fill("#resourceInfo", "For training only")
        op.click("#directory button")
        expect(op.locator("#resourceRows")).to_contain_text("Practice hall")
        c.click("[data-open=resources]")
        expect(c.locator("#content")).to_contain_text("Practice hall")
        c.click("#sheet [data-close]")
        op.click("[data-do=withdraw]")
        expect(op.locator("#resourceRows")).to_contain_text("No practice")
        print("Pass: temporary practice directory")
        go("simulation")
        op.select_option("#simScenarioSelect", "wind")
        op.click("#runSimBtn")
        expect(op.locator("#simStatus")).to_contain_text("Open simulation")
        c.click("#refreshLiveBtn")
        expect(c.locator("#condition")).to_contain_text("Strong winds")
        c.evaluate("async()=>await navigator.serviceWorker.ready.then(()=>true)")
        c.reload()
        expect(c.locator("#condition")).to_contain_text("Strong winds")
        context.set_offline(True)
        c.reload()
        expect(c.locator("#offlineBanner")).to_be_visible()
        expect(c.locator("#condition")).to_contain_text("Strong winds")
        c.bring_to_front()
        c.evaluate("""()=>{
          // Headless platforms cannot verify OS display. Exercise the app up to the platform boundary.
          Object.defineProperty(window,"Notification",{value:{permission:"granted"}});
          window.oscillators=0;
          const original=AudioContext.prototype.createOscillator;
          AudioContext.prototype.createOscillator=function(){window.audioCtx=this; window.oscillators++; return original.call(this)};
          window.notices=[];
          ServiceWorkerRegistration.prototype.showNotification=async function(title){window.notices.push(title)};
        }""")
        c.click("#alarms")
        c.check("#allowNotes")
        c.click("#alarmNow")
        expect(c.locator("#ringing")).to_be_visible()
        expect(c.locator("#ringHeadline")).to_contain_text("Local alarm")
        c.wait_for_function("oscillators===12 && audioCtx.state==='running' && notices.length===1")
        c.click("#silence")
        c.click("#alarms")
        c.click("#schedule")
        expect(c.locator("#timerStrip")).to_be_visible()
        expect(c.locator("#ringing")).to_be_visible(timeout=14000)
        expect(c.locator("#ringHeadline")).to_contain_text("Safety check reminder")
        c.wait_for_function("oscillators===24 && audioCtx.state==='running' && notices.length===2")
        c.click("#silence")
        print(
            "Pass: offline alarm, browser audio, 10-second reminder and notification calls (stubbed)"
        )
        c.click("#openHelpBtn")
        c.click("[data-need=other]")
        expect(c.locator("#helpResultBanner")).to_contain_text("NOT SENT")
        c.click("#helpModal [data-close]")
        context.set_offline(False)
        expect(c.locator("#requestList")).to_contain_text("Received by local server", timeout=10000)
        c.click("#requestList button")
        expect(c.locator("#requestList")).to_contain_text("Cancelled")
        print("Pass: wind simulation, offline reload, unsent queue, online retry, cancellation")
        context.set_offline(True)
        standalone = context.new_page()
        standalone.goto((Path(__file__).resolve().parents[1] / "OFFLINE_ALARM.html").as_uri())
        standalone.click("#sound", timeout=3000)
        standalone.wait_for_function("signal.output.state==='running' && ringing", timeout=3000)
        standalone.click("#stop")
        standalone.click("#start")
        expect(standalone.locator("#state")).to_contain_text("Safety check reminder", timeout=14000)
        standalone.click("#stop")
        print("Pass: standalone file alarm and timer offline")
        assert not errors, errors
        b.close()


def main():
    with tempfile.TemporaryDirectory() as temporary:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        pin = secrets.token_hex(12)
        env = dict(
            os.environ,
            COORDINATOR_PIN=pin,
            DATABASE_PATH=str(Path(temporary) / "test.db"),
            WATCH_AGENT_ENABLED="false",
            GEMINI_API_KEY="",
        )
        proc = subprocess.Popen(
            [sys.executable, "launch.py", "--no-browser", "--port", str(port)],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
        )
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Training server exited")
                try:
                    with urlopen(base + "/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Local test server did not start")
            exercise(base, pin)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
