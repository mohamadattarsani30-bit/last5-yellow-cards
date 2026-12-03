import csv
import datetime
import io
import json
import os
import sys
import urllib.request

# All 22 main European leagues on football-data.co.uk that publish match statistics (HY/AY)
LEAGUES = [
    ("E0", "لیگ برتر انگلیس", "England"),
    ("E1", "چمپیونشیپ انگلیس", "England"),
    ("E2", "لیگ ۱ انگلیس", "England"),
    ("E3", "لیگ ۲ انگلیس", "England"),
    ("EC", "نشنال لیگ انگلیس", "England"),
    ("SC0", "لیگ برتر اسکاتلند", "Scotland"),
    ("SC1", "چمپیونشیپ اسکاتلند", "Scotland"),
    ("SC2", "لیگ ۱ اسکاتلند", "Scotland"),
    ("SC3", "لیگ ۲ اسکاتلند", "Scotland"),
    ("D1", "بوندس‌لیگا آلمان", "Germany"),
    ("D2", "بوندس‌لیگا ۲ آلمان", "Germany"),
    ("I1", "سری آ ایتالیا", "Italy"),
    ("I2", "سری بی ایتالیا", "Italy"),
    ("SP1", "لالیگا اسپانیا", "Spain"),
    ("SP2", "سگوندا اسپانیا", "Spain"),
    ("F1", "لیگ ۱ فرانسه", "France"),
    ("F2", "لیگ ۲ فرانسه", "France"),
    ("N1", "اردیویژه هلند", "Netherlands"),
    ("B1", "ژوپیلر لیگ بلژیک", "Belgium"),
    ("P1", "لیگ برتر پرتغال", "Portugal"),
    ("T1", "سوپرلیگ ترکیه", "Turkey"),
    ("G1", "سوپرلیگ یونان", "Greece"),
]

# Try newest season first so it always pulls the active season on football-data.co.uk
SEASONS_TO_TRY = ["2627", "2526", "2425"]


def fetch_csv_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/csv,text/plain,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8-sig", errors="replace")


def parse_exact_datetime(date_str: str, time_str: str = ""):
    d = (date_str or "").strip()
    t = (time_str or "").strip()
    if not d:
        return None
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M", "%Y-%m-%d %H:%M"):
        if t:
            try:
                return datetime.datetime.strptime(f"{d} {t}", fmt)
            except ValueError:
                pass
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(d, fmt)
        except ValueError:
            pass
    return None


def safe_int(val):
    try:
        if val is None or str(val).strip() == "":
            return None
        return int(float(str(val).strip()))
    except ValueError:
        return None


def parse_league_rows(raw_csv: str, div_code: str, league_fa: str, country: str, season: str, today_dt: datetime.datetime):
    reader = csv.DictReader(io.StringIO(raw_csv))
    team_matches = {}
    valid_match_count = 0

    for row in reader:
        home = (row.get("HomeTeam") or "").strip()
        away = (row.get("AwayTeam") or "").strip()
        if not home or not away:
            continue

        dt = parse_exact_datetime(row.get("Date", ""), row.get("Time", ""))
        if dt is None or dt > today_dt + datetime.timedelta(days=1):
            continue

        fthg = safe_int(row.get("FTHG"))
        ftag = safe_int(row.get("FTAG"))
        hy = safe_int(row.get("HY"))
        ay = safe_int(row.get("AY"))

        # Require completed match score AND verified yellow card stats
        if fthg is None or ftag is None or hy is None or ay is None:
            continue

        valid_match_count += 1
        date_iso = dt.strftime("%Y-%m-%d")
        time_hm = dt.strftime("%H:%M") if (row.get("Time") or "").strip() else ""
        ref = (row.get("Referee") or "").strip()
        total_yc = hy + ay

        team_matches.setdefault(home, []).append({
            "ts": dt.timestamp(),
            "date": date_iso,
            "time": time_hm,
            "opponent": away,
            "venue": "H",
            "score": f"{fthg}-{ftag}",
            "teamYc": hy,
            "oppYc": ay,
            "totalYc": total_yc,
            "referee": ref,
        })

        team_matches.setdefault(away, []).append({
            "ts": dt.timestamp(),
            "date": date_iso,
            "time": time_hm,
            "opponent": home,
            "venue": "A",
            "score": f"{ftag}-{fthg}",
            "teamYc": ay,
            "oppYc": hy,
            "totalYc": total_yc,
            "referee": ref,
        })

    if valid_match_count == 0:
        return []

    teams_out = []
    for team_name, mlist in team_matches.items():
        # Strictly sort by exact match datetime descending (newest first) and slice top 5
        mlist.sort(key=lambda x: x["ts"], reverse=True)
        last5 = mlist[:5]
        n = len(last5)
        team_yc5 = sum(m["teamYc"] for m in last5)
        opp_yc5 = sum(m["oppYc"] for m in last5)
        total_yc5 = sum(m["totalYc"] for m in last5)

        clean_last5 = [
            {
                "date": m["date"],
                "time": m["time"],
                "opponent": m["opponent"],
                "venue": m["venue"],
                "score": m["score"],
                "teamYc": m["teamYc"],
                "oppYc": m["oppYc"],
                "totalYc": m["totalYc"],
                "referee": m["referee"],
            }
            for m in last5
        ]

        teams_out.append({
            "id": f"{div_code}-{team_name.lower().replace(' ', '-')}",
            "team": team_name,
            "leagueCode": div_code,
            "leagueName": league_fa,
            "country": country,
            "season": season,
            "matchesCount": n,
            "teamYc5": team_yc5,
            "oppYc5": opp_yc5,
            "totalYc5": total_yc5,
            "avgTeamYc": round(team_yc5 / n, 2),
            "avgTotalYc": round(total_yc5 / n, 2),
            "latestDate": clean_last5[0]["date"],
            "oldestDate": clean_last5[-1]["date"],
            "last5": clean_last5,
        })

    return teams_out


def main() -> None:
    now_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    all_teams = []
    leagues_meta = []

    for div_code, league_fa, country in LEAGUES:
        fetched = False
        for season in SEASONS_TO_TRY:
            url = f"https://www.football-data.co.uk/mmz4281/{season}/{div_code}.csv"
            try:
                raw_csv = fetch_csv_text(url)
                teams = parse_league_rows(raw_csv, div_code, league_fa, country, season, now_utc)
                if teams:
                    all_teams.extend(teams)
                    latest_in_league = max(t["latestDate"] for t in teams)
                    leagues_meta.append({
                        "code": div_code,
                        "name": league_fa,
                        "country": country,
                        "season": season,
                        "teamCount": len(teams),
                        "latestDate": latest_in_league,
                    })
                    print(f"[OK] {div_code} ({season}): {len(teams)} teams | latest: {latest_in_league}")
                    fetched = True
                    break
            except Exception as exc:
                print(f"[INFO] {div_code} ({season}) skipped: {exc}")
        if not fetched:
            print(f"[WARN] No yellow card stats found for {div_code}")

    if not all_teams:
        print("[ERROR] No teams fetched from football-data.co.uk!")
        sys.exit(1)

    # Default sort: highest team yellow cards in last 5 matches, then highest total match yellow cards
    all_teams.sort(key=lambda t: (t["teamYc5"], t["totalYc5"], t["latestDate"]), reverse=True)

    output = {
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "football-data.co.uk",
        "leagueCount": len(leagues_meta),
        "teamCount": len(all_teams),
        "leagues": leagues_meta,
        "teams": all_teams,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/teams_last5.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"[SUCCESS] Saved {len(all_teams)} teams across {len(leagues_meta)} leagues to data/teams_last5.json")


if __name__ == "__main__":
    main()
