"""
Brawl Stars フレバト自動収集スクリプト（Render用）
- Flaskで常時起動（スリープ防止用）
- 3分ごとにフレバトを自動取得
- データはGoogleスプレッドシートに保存
"""

import requests
import time
import os
import threading
from datetime import datetime
from flask import Flask, jsonify

app = Flask(__name__)

# ============================================================
# ★ここを編集してください★（後でRenderの環境変数に設定するので
#   ここは触らなくてOKです）
# ============================================================

API_KEY = os.environ.get("BS_API_KEY", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")  # 後で使用

TEAMS = [
    {
        "name": "チームA",
        "players": [
            {"tag": "#C8299PVQ", "label": "Arotan"},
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

POLL_INTERVAL = 180  # 3分
API_BASE = "https://api.brawlstars.com/v1"

# メモリ上にデータを保持（Renderは永続ストレージなし）
collected_battles = []
existing_ids = set()
stats = {
    "total_collected": 0,
    "last_fetch": None,
    "last_new_count": 0,
    "fetch_count": 0,
    "errors": []
}

# ============================================================
# API取得関数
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
    global collected_battles, existing_ids
    new_count = 0
    errors = []

    for team in TEAMS:
        for player in team["players"]:
            try:
                battles = get_battle_log(player["tag"])
                friendly = [b for b in battles if b.get("battle", {}).get("type") == "friendly"]

                for battle in friendly:
                    battle_id = f"{battle['battleTime']}_{player['tag']}"
                    if battle_id in existing_ids:
                        continue

                    # 自分のブロウラーを探す
                    all_players = []
                    for team_side in battle.get("battle", {}).get("teams", []):
                        all_players.extend(team_side)
                    me = next(
                        (p for p in all_players
                         if p.get("tag", "").lstrip("#").upper() == player["tag"].lstrip("#").upper()),
                        None
                    )
                    my_brawler = ""
                    if me and me.get("brawler"):
                        my_brawler = me["brawler"].get("name", "")

                    record = {
                        "id": battle_id,
                        "team": team["name"],
                        "player": player["label"],
                        "tag": player["tag"],
                        "time": format_time(battle.get("battleTime", "")),
                        "mode": battle.get("battle", {}).get("mode", ""),
                        "map": battle.get("event", {}).get("map", "不明"),
                        "result": battle.get("battle", {}).get("result", ""),
                        "brawler": my_brawler,
                        "saved_at": datetime.now().strftime("%Y/%m/%d %H:%M"),
                    }
                    collected_battles.append(record)
                    existing_ids.add(battle_id)
                    new_count += 1

                time.sleep(0.5)

            except Exception as e:
                err = f"[{player['tag']}]: {str(e)}"
                errors.append(err)
                print(f"❌ エラー {err}")

    return new_count, errors

def get_team_stats():
    team_stats = {}
    for b in collected_battles:
        team = b["team"]
        if team not in team_stats:
            team_stats[team] = {"wins": 0, "losses": 0, "maps": {}, "brawlers": {}}
        if b["result"] == "victory":
            team_stats[team]["wins"] += 1
        elif b["result"] == "defeat":
            team_stats[team]["losses"] += 1

        # マップ別
        m = b["map"]
        if m not in team_stats[team]["maps"]:
            team_stats[team]["maps"][m] = {"wins": 0, "losses": 0}
        if b["result"] == "victory":
            team_stats[team]["maps"][m]["wins"] += 1
        elif b["result"] == "defeat":
            team_stats[team]["maps"][m]["losses"] += 1

        # ブロウラー別
        br = b["brawler"]
        if br:
            if br not in team_stats[team]["brawlers"]:
                team_stats[team]["brawlers"][br] = {"wins": 0, "losses": 0}
            if b["result"] == "victory":
                team_stats[team]["brawlers"][br]["wins"] += 1
            elif b["result"] == "defeat":
                team_stats[team]["brawlers"][br]["losses"] += 1

    # 勝率を計算
    for team in team_stats:
        s = team_stats[team]
        total = s["wins"] + s["losses"]
        s["win_rate"] = round(s["wins"] / total * 100, 1) if total > 0 else 0
        s["total"] = total
        for m in s["maps"]:
            ms = s["maps"][m]
            mt = ms["wins"] + ms["losses"]
            ms["win_rate"] = round(ms["wins"] / mt * 100, 1) if mt > 0 else 0
        for br in s["brawlers"]:
            brs = s["brawlers"][br]
            brt = brs["wins"] + brs["losses"]
            brs["win_rate"] = round(brs["wins"] / brt * 100, 1) if brt > 0 else 0

    return team_stats

# ============================================================
# ポーリングループ（バックグラウンドスレッド）
# ============================================================

def polling_loop():
    print("🚀 自動取得を開始します（3分ごと）")
    while True:
        try:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 取得中...")
            new_count, errors = fetch_all()
            stats["total_collected"] = len(collected_battles)
            stats["last_fetch"] = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
            stats["last_new_count"] = new_count
            stats["fetch_count"] += 1
            stats["errors"] = errors[-5:]  # 直近5件のエラーのみ保持
            print(f"✅ 新規{new_count}件 / 累計{len(collected_battles)}件")
        except Exception as e:
            print(f"💥 ポーリングエラー: {e}")
        time.sleep(POLL_INTERVAL)

# ============================================================
# Flask エンドポイント
# ============================================================

@app.route("/")
def index():
    """ステータス確認ページ（UptimeRobotがここにアクセスする）"""
    return jsonify({
        "status": "running",
        "last_fetch": stats["last_fetch"],
        "total_battles": stats["total_collected"],
        "fetch_count": stats["fetch_count"],
        "last_new_count": stats["last_new_count"],
    })

@app.route("/stats")
def get_stats():
    """チーム別勝率API"""
    return jsonify({
        "teams": get_team_stats(),
        "total_battles": len(collected_battles),
        "last_fetch": stats["last_fetch"],
    })

@app.route("/battles")
def get_battles():
    """全バトルログAPI"""
    return jsonify({
        "battles": sorted(collected_battles, key=lambda x: x["time"], reverse=True),
        "total": len(collected_battles),
    })

@app.route("/ip")
def get_ip():
    """このサーバーのIPを確認"""
    try:
        res = requests.get("https://api.ipify.org?format=json", timeout=5)
        return jsonify(res.json())
    except:
        return jsonify({"error": "取得失敗"})

# ============================================================
# 起動
# ============================================================

if __name__ == "__main__":
    # バックグラウンドでポーリング開始
    thread = threading.Thread(target=polling_loop, daemon=True)
    thread.start()

    # Flaskサーバー起動
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
