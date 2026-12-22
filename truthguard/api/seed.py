"""Fill a running server with a little demo activity, so dashboards and Dev Mode have something to show.

    python -m truthguard.api.seed [--url http://127.0.0.1:8000]

Uses the public API with the demo sign-in, exactly as the UI does. Safe to run more than once (it adds more questions).
"""
from __future__ import annotations

import argparse
import sys

import httpx

QUESTIONS = [
    "How much notice do Data staff at Headquarters have to give before they quit?",
    "How much is the daily food allowance for Sales staff at Headquarters currently?",
    "How much time do I have to ask for money back on First Class fares on domestic routes?",
    "What deposit is needed for group bookings on Economy Saver fares on international routes?",
    "What was the deadline to ask for a refund for Student fares on domestic routes on 18 June 2019?",
    "How much time off for new parents do Engineering staff at regional offices get?",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    base = ap.parse_args().url.rstrip("/")
    h = {"X-TruthGuard-CSRF": "1"}

    def client(role: str) -> httpx.Client:
        c = httpx.Client(base_url=base, timeout=120, headers=h)
        c.post("/api/auth/demo-login", json={"role": role}).raise_for_status()
        return c

    user, admin = client("end_user"), client("admin")
    made = []
    for q in QUESTIONS:
        r = user.post("/api/questions", json={"question": q})
        r.raise_for_status()
        made.append(r.json())
        print(f"{r.json()['status']:<20} {q}")
    doubted = next((m for m in made if m["status"] == "CONFLICT_RESOLVED" and not m["escalation"]), None)
    if doubted:
        user.post(f"/api/questions/{doubted['id']}/escalate", json={"reason": "I was told a different number last week."}).raise_for_status()
    esc = admin.get("/api/escalations").json()["items"]
    if esc:
        admin.patch(f"/api/escalations/{esc[-1]['id']}", json={"action": "take"}).raise_for_status()
    print(f"{len(made)} questions, {len(esc)} escalations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
