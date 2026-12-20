"""Record every scene of the demo video with Playwright + Microsoft Edge (1920x1080).

Flow:
  1. A visible Edge window opens volunteer.html. YOU sign in (Cognito). The script never sees the password;
     it only reads the resulting ID token from the signed-in tab and keeps it in memory for later pages.
  2. Live scenes: public site (village check), volunteer flow (LIVE check -> alert -> "I will irrigate").
  3. Refresh AWS views (virtual sensor run + aws_views.py) so Step Functions / IoT / CloudWatch show tonight's runs.
  4. Local scene pages (title, architecture, Step Functions, IoT, CloudWatch, close) and india.html.
Writes demo/out/clips.json with, per scene, the raw video, where its content starts, and how long it was held.
Usage: python demo/record.py [--profile bharathG] [--only 03-public,07-india] [--skip-volunteer]
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import os

import boto3

# Playwright records video with an ffmpeg it looks for under PLAYWRIGHT_BROWSERS_PATH; reuse imageio-ffmpeg's.
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(__file__).resolve().parent / "out" / "pw"))
from playwright.sync_api import sync_playwright  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
RAW = OUT / "raw"
APP = "https://main.d2e0jhr4fjhi8e.amplifyapp.com"
SIZE = {"width": 1920, "height": 1080}
LIVE_VIEW = {"width": 1440, "height": 810}  # live app pages are recorded zoomed (1.33x) so the text is readable
OVERLAY = (HERE / "pages" / "overlay.js").read_text(encoding="utf-8")

spec = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
SCENES = {s["id"]: s for s in spec["scenes"]}
DUR = json.loads((OUT / "audio" / "durations.json").read_text(encoding="utf-8"))
KAJAL = DUR["kajal-alert"]


def scene_page(ctx, sid, token=None):
    page = ctx.new_page()
    created = time.time()
    params = json.dumps({"text": SCENES[sid]["text"], "dur": DUR[sid]})
    page.add_init_script(f"window.__SCENE = {params};")
    if token:
        page.add_init_script(
            f"if (location.origin === {json.dumps(APP)}) sessionStorage.setItem('id_token', {json.dumps(token)});")
    page.add_init_script(OVERLAY)
    return page, created


def go(page, created):
    """Mark the start of the scene content: captions count from here, the build trims everything before."""
    page.evaluate("localStorage.setItem('__sceneStart', String(Date.now()))")
    return time.time(), time.time() - created


def hold_until(t_start, seconds):
    left = seconds - (time.time() - t_start)
    if left > 0:
        time.sleep(left)


def finish(page, sid, offset, t_start, clips):
    held = time.time() - t_start
    video = page.video
    page.close()
    clips[sid] = {"video": str(video.path()), "offset": round(offset, 2), "held": round(held, 2)}
    print(f"  recorded {sid}: offset {offset:.1f}s, held {held:.1f}s (narration {DUR[sid]:.1f}s)")


# ---------- scenes ----------

def local(ctx, sid, page_name, clips, tail=0.6):
    page, created = scene_page(ctx, sid)
    page.goto((HERE / "pages" / f"{page_name}.html").as_uri())
    page.wait_for_load_state("networkidle")
    t, off = go(page, created)
    hold_until(t, DUR[sid] + tail)
    finish(page, sid, off, t, clips)


def public(ctx, clips):
    sid = "03-public"
    page, created = scene_page(ctx, sid)
    page.goto(APP + "/")
    page.wait_for_selector("#cards .card", timeout=60000)
    page.wait_for_timeout(1500)
    t, off = go(page, created)
    page.wait_for_timeout(800)
    page.locator("#vc-text").scroll_into_view_if_needed()
    page.click("#vc-text")
    page.keyboard.type("Gulmarg", delay=110)
    page.keyboard.press("Enter")
    page.wait_for_selector("#vc-results button.vc-result", timeout=20000)
    page.wait_for_timeout(700)
    page.locator("#vc-results button.vc-result").first.click()
    page.wait_for_function("document.querySelector('#vc-card') && /Irrigate|सिंचाई|ਸਿੰਚਾਈ|risk|ख़तरा/i.test(document.querySelector('#vc-card').innerText)", timeout=30000)
    page.locator("#vc-card").scroll_into_view_if_needed()
    hold_until(t, max(time.time() - t, 9.0))
    page.click(".lang button[data-lang='hi']")
    page.wait_for_timeout(1500)
    page.click(".lang button[data-lang='pa']")
    page.wait_for_timeout(1500)
    page.click(".lang button[data-lang='hi']")
    hold_until(t, DUR[sid] - 0.3)
    listen = page.locator("#vc-card button", has_text="Listen")
    if listen.count():
        listen.first.click()
    clips_kajal_at = time.time() - t
    help_panel = page.locator("#vc-card details, #vc-card .help")
    if help_panel.count():
        help_panel.first.scroll_into_view_if_needed()
    hold_until(t, DUR[sid] + KAJAL + 0.8)
    finish(page, sid, off, t, clips)
    clips[sid]["kajal_at"] = round(clips_kajal_at, 2)


def volunteer(ctx, token, clips):
    sid = "04-volunteer"
    page, created = scene_page(ctx, sid, token)
    page.goto(APP + "/volunteer.html")
    page.wait_for_selector("#app-view:not([hidden])", timeout=30000)
    page.wait_for_selector("#farmers-body tr", timeout=30000)
    page.wait_for_timeout(1200)
    t, off = go(page, created)
    page.locator("#farmers-body").scroll_into_view_if_needed()
    page.wait_for_timeout(2600)
    page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
    page.wait_for_timeout(1800)
    page.click("#run-tonight")
    page.wait_for_timeout(1500)
    page.locator("#alerts-body").scroll_into_view_if_needed()
    link = None
    for _ in range(12):
        page.wait_for_timeout(2500)
        page.click("#alerts-refresh")
        page.wait_for_timeout(1200)
        rows = page.locator("#alerts-body tr", has=page.locator(".status-badge.SENT"))
        if rows.count():
            link = rows.first.locator("a[href*='#/alert/']").first.get_attribute("href")
            break
    if not link:
        print("  no SENT alert appeared: showing the board only")
        hold_until(t, DUR[sid] + 0.6)
        return finish(page, sid, off, t, clips)
    page.wait_for_timeout(1200)
    page.goto(APP + "/" + link)
    page.wait_for_selector("#ack-btn", timeout=30000)
    page.wait_for_timeout(2200)
    page.click("#ack-btn")
    page.wait_for_function("/Confirmed/.test(document.getElementById('ack-status').innerText)", timeout=30000)
    page.wait_for_timeout(2200)
    hold_until(t, DUR[sid] + 0.6)
    finish(page, sid, off, t, clips)


def india(ctx, clips):
    sid = "07-india"
    page, created = scene_page(ctx, sid)
    page.goto(APP + "/india.html")
    page.wait_for_selector("#t-table tbody tr", timeout=60000)
    page.wait_for_timeout(2500)
    t, off = go(page, created)
    page.wait_for_timeout(3200)
    page.locator("#c-states").scroll_into_view_if_needed()
    page.wait_for_timeout(1500)
    winters = page.locator("#h-winter option")
    if winters.count() > 1:
        page.select_option("#h-winter", index=min(2, winters.count() - 1))
    page.wait_for_timeout(1800)
    page.locator("#c-trend").scroll_into_view_if_needed()
    page.select_option("#h-state", value="HP")
    hold_until(t, DUR[sid] + 0.6)
    finish(page, sid, off, t, clips)


def start_live_alerts(profile):
    """Without a volunteer sign-in: run the same LIVE check the 'Check tonight' button runs, for the at-risk farms."""
    s = boto3.Session(profile_name=profile, region_name="us-east-1")
    lam = s.client("lambda")
    names = {f["FunctionName"] for f in lam.list_functions(MaxItems=200)["Functions"]}
    admin = next(n for n in names if "AdminFn" in n)
    evaluate = next(n for n in names if "EvaluateFn" in n)
    table = s.resource("dynamodb").Table(json.loads((ROOT / "cdk-outputs.json").read_text(encoding="utf-8"))["PalaAlert"]["DataTable"])
    from boto3.dynamodb.conditions import Key
    farms = [json.loads(i["payload"]) for i in table.query(KeyConditionExpression=Key("pk").eq("FARMER"))["Items"]]
    cold = [f for f in farms if f["place"]["name"] in ("Gulmarg", "Sonamarg")]
    for f in cold:
        if f["place"]["name"] == "Gulmarg" and not (f.get("device") or {}).get("auto_irrigation"):
            event = {"httpMethod": "POST", "path": f"/admin/farmers/{f['id']}/device", "resource": "/admin/{proxy+}",
                     "requestContext": {"authorizer": {"claims": {"cognito:groups": "volunteers", "email": "demo-recorder"}}},
                     "body": json.dumps({"auto_irrigation": True})}
            print("  auto-irrigation on (Gulmarg):", json.loads(lam.invoke(FunctionName=admin, Payload=json.dumps(event).encode())["Payload"].read())["statusCode"])
    res = json.loads(lam.invoke(FunctionName=evaluate, Payload=json.dumps({"farmers": [f["id"] for f in cold]}).encode())["Payload"].read())
    print("  live check:", [(x["village"], x["level"]) for x in res.get("started", [])])
    gul = next((f["id"] for f in cold if f["place"]["name"] == "Gulmarg"), None)
    for _ in range(20):
        time.sleep(3)
        items = [json.loads(i["payload"]) for i in table.query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq("NIGHT#" + res["night"]))["Items"]]
        sent = [a for a in items if a["status"] == "SENT"]
        sent.sort(key=lambda a: a["created_at"], reverse=True)          # newest first
        sent.sort(key=lambda a: a["farmer"]["id"] != gul)               # Gulmarg (auto-irrigation) first
        if sent:
            print("  alert ready:", sent[0]["farmer"]["id"], sent[0]["level"])
            return sent[0]["id"]
    return None


def alert_page(ctx, alert_id, clips):
    sid = "04-volunteer"
    page, created = scene_page(ctx, sid)
    page.goto(APP + "/#/alert/" + alert_id)
    page.wait_for_selector("#ack-btn", timeout=30000)
    page.wait_for_timeout(1500)
    t, off = go(page, created)
    page.wait_for_timeout(2500)
    page.mouse.wheel(0, 380)
    hold_until(t, DUR[sid] - 4.5)
    page.locator("#ack-btn").scroll_into_view_if_needed()
    page.wait_for_timeout(900)
    page.click("#ack-btn")
    page.wait_for_function("/Confirmed/.test(document.getElementById('ack-status').innerText)", timeout=30000)
    hold_until(t, DUR[sid] + 1.2)
    finish(page, sid, off, t, clips)


def sign_in(ctx):
    page = ctx.new_page()
    page.goto(APP + "/volunteer.html")
    page.bring_to_front()
    print("\n>>> Sign in to the volunteer dashboard in the Edge window (Sign in, then your email and password). Waiting up to 10 minutes...\n", flush=True)
    token = None
    for i in range(450):
        for pg in list(ctx.pages):
            try:
                if pg.url.startswith(APP):
                    token = pg.evaluate("sessionStorage.getItem('id_token')") or token
                    if token:
                        page = pg
                        break
            except Exception:
                pass
        if token:
            break
        if i % 15 == 0:
            print("  waiting for sign-in... tabs:", [pg.url.split("?")[0][:60] for pg in ctx.pages], flush=True)
        time.sleep(2)
    if not token:
        raise SystemExit("Sign-in did not finish in time.")
    page.wait_for_selector("#farmers-body tr", timeout=30000)
    # Before recording: make sure the coldest registered farm has auto-irrigation on (plan: one farm only).
    row = page.locator("#farmers-body tr", has_text="Gulmarg")
    toggle = row.locator("button", has_text="Auto-irrigation OFF")
    if toggle.count():
        toggle.first.click()
        page.wait_for_timeout(2500)
        print("  auto-irrigation turned on for the Gulmarg farm")
    page.close()
    print("Signed in. Recording starts now; please don't touch the window.", flush=True)
    return token


def refresh_views(profile):
    s = boto3.Session(profile_name=profile, region_name="us-east-1")
    fn = next(f["FunctionName"] for f in s.client("lambda").list_functions(MaxItems=200)["Functions"] if "VirtualSensorFn" in f["FunctionName"])
    print("  virtual sensor:", s.client("lambda").invoke(FunctionName=fn)["Payload"].read().decode())
    subprocess.run([sys.executable, str(HERE / "aws_views.py"), "--profile", profile], check=True,
                   stdout=subprocess.DEVNULL)


def main():
    args = sys.argv[1:]
    profile = args[args.index("--profile") + 1] if "--profile" in args else "bharathG"
    only = set(args[args.index("--only") + 1].split(",")) if "--only" in args else None
    want = lambda sid: only is None or sid in only  # noqa: E731
    RAW.mkdir(parents=True, exist_ok=True)
    clips_file = OUT / "clips.json"
    clips = json.loads(clips_file.read_text(encoding="utf-8")) if clips_file.exists() else {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=False, args=["--window-size=1940,1200", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport=SIZE, record_video_dir=str(RAW), record_video_size=SIZE, device_scale_factor=1)
        live = browser.new_context(viewport=LIVE_VIEW, record_video_dir=str(RAW), record_video_size=SIZE, device_scale_factor=1)
        token = None
        if want("04-volunteer") and "--skip-volunteer" not in args:
            token = sign_in(live)
        if want("03-public"):
            public(live, clips)
        if token:
            volunteer(live, token, clips)
            time.sleep(8)
        elif want("04-volunteer"):
            alert_id = start_live_alerts(profile)
            if alert_id:
                alert_page(live, alert_id, clips)
            time.sleep(6)
        if want("05-stepfunctions") or want("06-iot") or want("08-cloudwatch"):
            refresh_views(profile)
        for sid, name in (("01-title", "title"), ("02-arch", "architecture"), ("05-stepfunctions", "stepfunctions"),
                          ("06-iot", "iot"), ("08-cloudwatch", "cloudwatch"), ("09-close", "close")):
            if want(sid):
                local(ctx, sid, name, clips)
        if want("07-india"):
            india(live, clips)
        live.close()
        ctx.close()
        browser.close()
    clips_file.write_text(json.dumps(clips, indent=1), encoding="utf-8")
    print("clips:", ", ".join(sorted(clips)))


if __name__ == "__main__":
    main()
