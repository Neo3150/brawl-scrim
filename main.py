"""
Brawl Stars フレバト自動収集スクリプト（Render用・修正版）
"""

import requests
import time
import os
import threading
from datetime import datetime
from flask import Flask, jsonify

app = Flask(__name__)

# ============================================================
# ★チームとプレイヤーをここに設定してください★
# ============================================================

TEAMS = [
    {
        "name": "チームA",
        "players": [
            {"tag": "#AAAAAAA", "label": "プレイヤー1"},
            {"tag": "#BBBBBBB", "label": "プレイヤー2"},
            {"tag": "#CCCCCCC", "label": "プレイヤー3"},
        ]
    },
    {
        "name": "チームB",
        "players": [
            {"tag": "#DDDDDDD", "label": "プレイヤー4"},
            {"tag": "#EEEEEEE", "label": "プレイヤー5"},
            {"tag": "#FFFFFFF", "label": "プレイヤー6"},
        ]
    },
]

# ============================================================
# 設定
# ============================================================

API_KEY       = os.environ.get("BS_API_KEY", "")
POLL_INTERVAL = 180
API_BASE      = "https://api.brawlstars.com/v1"

collected_battles = []
existing_ids      = set()
stats = {
    "total": 0,
    "last_fetch": None,
    "last_new": 0,
    "fetch_count": 0,
    "errors": [],
    "started": False,
}

# ============================================================
# 取得ロジック
# ============================================================

def encode_tag(tag):
    return "%23" + tag.lstrip("#").upper()

def format_time(raw):
    try:
        return f"{raw[0:4]}/{raw[4:6]}/{raw[6:8]} {raw[9:11]}:{raw[11:13]}"
    except:
        return raw

def get_battle_log(tag):
    url = f"{API_BASE}/players/{encode_tag(tag)}/battlelog"
    res = requests.get(
        url,
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=10
    )
    if res.status_code != 200:
        raise Exception(f"HTTP {res.status_code}")
    return res.json().get("items", [])

def fetch_all():
    new_count = 0
    errors = []
    for team in TEAMS:
        for player in team["players"]:
            try:
                battles = get_battle_log(player["tag"])
                friendly = [b for b in battles if b.get("battle", {}).get("type") == "friendly"]
                for battle in friendly:
                    bid = f"{battle['battleTime']}_{player['tag']}"
                    if bid in existing_ids:
                        continue
                    all_players = []
                    for side in battle.get("battle", {}).get("teams", []):
                        all_players.extend(side)
                    me = next(
                        (p for p in all_players
                         if p.get("tag","").lstrip("#").upper() == player["tag"].lstrip("#").upper()),
                        None
                    )
                    brawler = ""
                    if me and me.get("brawler"):
                        brawler = me["brawler"].get("name", "")
                    rec = {
                        "id": bid,
                        "team": team["name"],
                        "player": player["label"],
                        "tag": player["tag"],
                        "time": format_time(battle.get("battleTime", "")),
                        "mode": battle.get("battle", {}).get("mode", ""),
                        "map": battle.get("event", {}).get("map", "不明"),
                        "result": battle.get("battle", {}).get("result", ""),
                        "brawler": brawler,
                        "saved_at": datetime.now().strftime("%Y/%m/%d %H:%M"),
                    }
                    collected_battles.append(rec)
                    existing_ids.add(bid)
                    new_count += 1
                time.sleep(0.5)
            except Exception as e:
                err = f"{player['tag']}: {e}"
                errors.append(err)
                print(f"❌ {err}")
    return new_count, errors

def get_team_stats():
    team_stats = {}
    for b in collected_battles:
        t = b["team"]
        if t not in team_stats:
            team_stats[t] = {"wins":0,"losses":0,"maps":{},"brawlers":{}}
        if b["result"] == "victory":  team_stats[t]["wins"] += 1
        elif b["result"] == "defeat": team_stats[t]["losses"] += 1
        m = b["map"]
        if m not in team_stats[t]["maps"]:
            team_stats[t]["maps"][m] = {"wins":0,"losses":0}
        if b["result"] == "victory":  team_stats[t]["maps"][m]["wins"] += 1
        elif b["result"] == "defeat": team_stats[t]["maps"][m]["losses"] += 1
        br = b["brawler"]
        if br:
            if br not in team_stats[t]["brawlers"]:
                team_stats[t]["brawlers"][br] = {"wins":0,"losses":0}
            if b["result"] == "victory":  team_stats[t]["brawlers"][br]["wins"] += 1
            elif b["result"] == "defeat": team_stats[t]["brawlers"][br]["losses"] += 1
    for t in team_stats:
        s = team_stats[t]
        total = s["wins"] + s["losses"]
        s["win_rate"] = round(s["wins"]/total*100,1) if total>0 else 0
        s["total"] = total
        for m in s["maps"]:
            ms = s["maps"][m]; mt = ms["wins"]+ms["losses"]
            ms["win_rate"] = round(ms["wins"]/mt*100,1) if mt>0 else 0
        for br in s["brawlers"]:
            bs = s["brawlers"][br]; bt = bs["wins"]+bs["losses"]
            bs["win_rate"] = round(bs["wins"]/bt*100,1) if bt>0 else 0
    return team_stats

# ============================================================
# バックグラウンドポーリング
# ============================================================

def polling_loop():
    stats["started"] = True
    print("🚀 自動取得スタート（3分ごと）")
    while True:
        try:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 取得中...")
            n, errs = fetch_all()
            stats["total"]       = len(collected_battles)
            stats["last_fetch"]  = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
            stats["last_new"]    = n
            stats["fetch_count"] += 1
            stats["errors"]      = errs[-5:]
            print(f"✅ 新規{n}件 / 累計{len(collected_battles)}件")
        except Exception as e:
            print(f"💥 ループエラー: {e}")
        time.sleep(POLL_INTERVAL)

# gunicornでもスレッドが起動するようモジュールロード時に実行
_thread = threading.Thread(target=polling_loop, daemon=True)
_thread.start()

# ============================================================
# Flask エンドポイント
# ============================================================

@app.route("/")
def index():
    return jsonify({
        "status": "running",
        "started": stats["started"],
        "last_fetch": stats["last_fetch"],
        "total_battles": stats["total"],
        "fetch_count": stats["fetch_count"],
        "last_new_count": stats["last_new"],
        "errors": stats["errors"],
    })

@app.route("/stats")
def get_stats():
    return jsonify({
        "teams": get_team_stats(),
        "total_battles": len(collected_battles),
        "last_fetch": stats["last_fetch"],
    })

@app.route("/battles")
def get_battles():
    return jsonify({
        "battles": sorted(collected_battles, key=lambda x: x["time"], reverse=True),
        "total": len(collected_battles),
    })

@app.route("/ip")
def get_ip():
    try:
        res = requests.get("https://api.ipify.org?format=json", timeout=5)
        return jsonify(res.json())
    except:
        return jsonify({"error": "取得失敗"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)