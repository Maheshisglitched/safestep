"""Start the local, single-user SafeStep training build."""

import argparse
import os
import secrets
import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn
from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "mumbai": "flash_flood",
    "delhi": "smog",
    "dhule": "water_scarcity",
    "pune": "clear",
    "nashik": "night",
    "nagpur": "heatwave",
    "jalgaon": "storm",
    "sambhajinagar": "cloudy",
}


def setup():
    env = ROOT / ".env"
    if not env.exists():
        with env.open("x", encoding="utf-8") as handle:
            handle.write((ROOT / ".env.example").read_text(encoding="utf-8"))
    if (
        not os.getenv("COORDINATOR_PIN")
        and not (dotenv_values(env).get("COORDINATOR_PIN") or "").strip()
    ):
        pin = str(secrets.randbelow(90000000) + 10000000)
        set_key(str(env), "COORDINATOR_PIN", pin, quote_mode="never")
        print("New local coordinator PIN (saved in .env):", pin, flush=True)
    else:
        print("Use COORDINATOR_PIN from .env or your environment.", flush=True)


def seed():
    from backend import config, db, main

    db.init_db()
    saved = config.GEMINI_API_KEY
    config.GEMINI_API_KEY = ""
    try:
        for city, scenario in SAMPLES.items():
            with db.get_conn() as conn:
                row = conn.execute(
                    "SELECT expires_at FROM plans WHERE location=? AND is_simulated=1 ORDER BY id DESC LIMIT 1",
                    (city,),
                ).fetchone()
            if not row or not row[0] or row[0] <= db.utc_now_iso():
                main._execute_pipeline(city, scenario)
    finally:
        config.GEMINI_API_KEY = saved


def start():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--no-samples",
        action="store_true",
        help="Open Live and skip generating training scenarios.",
    )
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    os.chdir(ROOT)
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError as exc:
            raise SystemExit(
                "Port unavailable. Close your previous server or use python launch.py --port 8011"
            ) from exc
    if not os.getenv("COORDINATOR_PIN"):
        setup()
    if not args.no_samples:
        seed()
    base = f"http://127.0.0.1:{args.port}"
    url = base + ("/" if args.no_samples else "/?mode=simulated&location=mumbai")
    print(
        f"Citizen: {url}\nCoordinator: {base}/coordinator\nVolunteer: {base}/volunteer\nPractice server only. Press Ctrl+C to stop.",
        flush=True,
    )
    if not args.no_browser:
        threading.Timer(1.6, webbrowser.open, args=(url,)).start()
    uvicorn.run("backend.main:app", host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    start()
