#!/usr/bin/env python3
"""Rebuild data.js from exported hub collections.

Usage: python3 -I tools/update.py batches.txt briefings.txt kb.txt meta.txt

Each file holds one JSON document per line: {"id": ..., "data": {...}}.
Nothing is written unless every check passes, so a bad export leaves the
site as it was.
"""
import datetime
import json
import os
import re
import sys

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data.js")
KB = {"gauges", "debates", "instruments", "ai", "library", "calendar", "sources"}
THEMES = {"cf", "pf", "df", "ai", "ac", "gp"}
TYPES = {"report", "policy", "deal", "paper", "news", "data"}
NEED = ["id", "title", "source", "url", "date", "type", "themes", "verified",
        "summary", "findings", "why", "policy", "finance"]


def kind(doc_id, d):
    if isinstance(d.get("items"), list) and "created" in d:
        return "batches"
    if d.get("kind") in ("daily", "weekly"):
        return "briefings"
    if doc_id in KB and isinstance(d.get("rows"), list):
        return "kb"
    if doc_id == "status" and "updated" in d:
        return "status"
    return None


def real_date(s):
    try:
        return datetime.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def main(paths):
    hub = {"batches": {}, "briefings": {}, "kb": {}, "status": None}
    bad = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                row = json.loads(line)
                if "id" not in row or not isinstance(row.get("data"), dict):
                    if row.get("nextCursor"):
                        bad.append(f"{path}: export is incomplete, fetch the next page too")
                    continue
                k = kind(row["id"], row["data"])
                if k is None:
                    bad.append(f"{path}: unexpected document {row['id']!r}")
                elif k == "status":
                    hub["status"] = row["data"]
                else:
                    hub[k][row["id"]] = row["data"]

    items = {}
    limit = datetime.date.today() + datetime.timedelta(days=1)
    for bid, b in sorted(hub["batches"].items(), key=lambda x: str(x[1]["created"])):
        for i in b["items"]:
            name = f"{bid}/{i.get('id')}"
            if i.get("removed") and i.get("id"):
                items[i["id"]] = i
                continue
            missing = [k for k in NEED if not i.get(k)]
            if missing:
                bad.append(f"{name}: missing {', '.join(missing)}")
                continue
            d = real_date(i["date"])
            if d is None or d > limit:
                bad.append(f"{name}: bad date {i['date']}")
            for u in [i["url"]] + [a.get("url", "") for a in i.get("alt", [])]:
                if not u.startswith("https://"):
                    bad.append(f"{name}: bad link {u}")
            if i["type"] not in TYPES or not set(i["themes"]) <= THEMES:
                bad.append(f"{name}: unknown type or theme")
            if i["verified"] not in ("read", "extract", "reported"):
                bad.append(f"{name}: unknown source check")
            items[i["id"]] = i

    for bid, b in hub["briefings"].items():
        ids = [x["id"] for x in b.get("items", [])] + [x for s in b.get("sections", []) for x in s.get("ids", [])]
        if b.get("read"):
            ids.append(b["read"])
        for x in ids:
            if x not in items:
                bad.append(f"briefing {bid}: no item {x}")
    if set(hub["kb"]) != KB:
        bad.append(f"learning sections missing: {sorted(KB - set(hub['kb']))}")
    if not hub["status"] or not items or not hub["briefings"]:
        bad.append("status, items or briefings are missing")

    # A shrinking hub means a partial export.
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = json.loads(re.sub(r"^window\.HUB=|;\s*$", "", f.read()))
        for part in ("batches", "briefings"):
            lost = sorted(set(old[part]) - set(hub[part]))
            if lost:
                bad.append(f"{part} on the site but not in this export: {', '.join(lost)}")

    if bad:
        print("Nothing written. Problems found:", *bad, sep="\n- ")
        return 1
    text = json.dumps(hub, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        f.write("window.HUB=" + text + ";\n")
    os.replace(OUT + ".tmp", OUT)
    print(f"data.js written: {len(items)} items, {len(hub['briefings'])} briefings, "
          f"updated {hub['status']['updated']}, {os.path.getsize(OUT) // 1024} KB")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
