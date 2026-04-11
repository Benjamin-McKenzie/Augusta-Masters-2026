import os
import json
import gspread
import pytz
import datetime
import requests 
from bs4 import BeautifulSoup 
from google.oauth2.service_account import Credentials

# 1 - Authentication 
creds_json = json.loads(os.environ["GCP_CREDS"])
scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_info(creds_json, scopes=scope)
client = gspread.authorize(creds)

# 2 - open sheet
sheet = client.open("Augusta_Masters_2026").sheet1

def get_masters_scores():
    url = "https://www.espn.com/golf/leaderboard"
    player_data = {}
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table', {'class': 'Table'})
        
        # Dynamically find column indices from the header
        headers_row = table.find('tr', {'class': 'Table__TR'})
        header_cols = [th.get_text(strip=True).upper() for th in headers_row.find_all('th')]
        
        name_idx = header_cols.index('PLAYER') if 'PLAYER' in header_cols else 2
        score_idx = header_cols.index('SCORE') if 'SCORE' in header_cols else 3
        thru_idx = header_cols.index('THRU') if 'THRU' in header_cols else 5
        tot_idx = header_cols.index('TOT') if 'TOT' in header_cols else -1

        for row in table.find_all('tr')[1:]:
            cols = row.find_all('td')
            if len(cols) < max(name_idx, score_idx, thru_idx): continue 
            
            name_link = cols[name_idx].find('a')
            if not name_link: continue
            name = name_link.get_text(strip=True).replace('(a)', '').strip()
            
            raw_score = cols[score_idx].get_text(strip=True).upper()
            thru = cols[thru_idx].get_text(strip=True)
            if not thru or thru == "--": thru = "Pre"
            
            if "CUT" in raw_score:
                try:
                    total_strokes = int(cols[tot_idx].get_text(strip=True))
                    score = total_strokes - 144 
                except:
                    score = 20 
            elif raw_score in ["E", "PAR", "EVEN", "-", ""]:
                score = 0
            else:
                try:
                    clean_score = raw_score.replace('+', '').replace('−', '-').replace('–', '-')
                    score = int(clean_score)
                except:
                    score = 0 
            
            player_data[name] = {"score": score, "thru": thru}
            
        return player_data
    except Exception as e:
        print(f"Scraper Error: {e}")
        return {}

def update_leaderboard():
    draft = {
        "Shane": ["Scottie Scheffler", "Patrick Cantlay", "Shane Lowry", "Sungjae Im"],
        "Erik": ["Xander Schauffele", "Jordan Spieth", "Chris Gotterup", "Sepp Straka"],
        "Shorts": ["Bryson DeChambeau", "Collin Morikawa", "Akshay Bhatia", "Jacob Bridgeman"],
        "KT": ["Jon Rahm", "Patrick Reed", "Si Woo Kim", "Nicolai Højgaard"],
        "Charles": ["Ludvig Åberg", "Hideki Matsuyama", "Min Woo Lee", "Maverick McNealy"],
        "AF": ["Cameron Young", "Justin Rose", "Corey Conners", "Adam Scott"],
        "Jimbo": ["Rory McIlroy", "Robert MacIntyre", "Brooks Koepka", "Russell Henley"],
        "Zach": ["Tommy Fleetwood", "Matt Fitzpatrick", "Viktor Hovland", "Justin Thomas"],
    }
    
    stats = get_masters_scores()
    if not stats: return

    # --- 0. TIME LOGIC ---
    now_est = datetime.datetime.now(pytz.utc).astimezone(pytz.timezone("US/Eastern"))
    est_today = now_est.strftime("%A").lower()
    # Thursday=1, Friday=2, etc.
    day_map = {"thursday": 1, "friday": 2, "saturday": 3, "sunday": 4}
    curr_round = day_map.get(est_today, 1)

    # --- 1. PERSISTENCE LOGIC: Get Yesterday's Baseline ---
    yesterday_scores = {}
    try:
        baseline_map = {"friday": "Thursday", "saturday": "Friday", "sunday": "Saturday"}
        target_sheet_name = baseline_map.get(est_today, "Thursday")
        
        baseline_sheet = client.open("Augusta_Masters_2026").worksheet(target_sheet_name)
        baseline_data = baseline_sheet.get_all_values()
        
        for row in baseline_data[1:]: 
            roster_items = row[3].split(" | ")
            for item in roster_items:
                p_name = item.split(":")[0].strip()
                p_score_str = item.split(":")[1].split("(")[0].strip()
                yesterday_scores[p_name] = int(p_score_str)
    except Exception as e:
        print(f"Persistence Error: {e}")

    # --- 2. TREND DATA LOGIC (REPLACED BY trend_updater.py) ---
    # Commented out to avoid duplication with your separate JSON-based updater.
    """
    hole_map = {p: (int(d["thru"]) if d["thru"].isdigit() else (18 if d["thru"] == "F" else 0)) 
                for p, d in stats.items()}
    try:
        trend_sheet = client.open("Augusta_Masters_2026").worksheet("TrendData")
        existing_rows = trend_sheet.get_all_values()
        for manager, roster in draft.items():
            roster_holes = [hole_map.get(p, 0) for p in roster]
            team_hole = max(roster_holes)
            if team_hole > 0:
                team_score = sum([stats.get(p, {"score": yesterday_scores.get(p, 0)})["score"] for p in roster])
                is_duplicate = any(len(row) >= 4 and row[0] == str(team_hole) and row[1] == manager and row[3] == str(curr_round) for row in existing_rows)
                if not is_duplicate:
                    trend_sheet.append_row([team_hole, manager, team_score, curr_round])
    except Exception as e:
        print(f"Trend Error: {e}")
    """

    # --- 3. OFFICIAL STANDINGS UPDATE ---
    sheet.clear()
    est_now_str = now_est.strftime("%m/%d/%Y %I:%M %p")
    sheet.append_row([f"Last Updated: {est_now_str} EST"])
    sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])

    final_list = []
    for manager, roster in draft.items():
        total_team_score = 0
        breakdown_parts = []
        for p in roster:
            p_data = stats.get(p)
            if p_data:
                s = p_data["score"]
                t_label = p_data["thru"]
                # Apply Cut Penalty (+8 per round starting Saturday)
                if "CUT" in t_label.upper():
                    if curr_round == 3: s += 8
                    elif curr_round == 4: s += 16
            else:
                s = yesterday_scores.get(p, 0)
                t_label = "N/A"
            total_team_score += s
            breakdown_parts.append(f"{p}: {s} ({t_label})")
        final_list.append([manager, total_team_score, " | ".join(breakdown_parts)])

    final_list.sort(key=lambda x: x[1])
    for idx, row in enumerate(final_list, start=1):
        sheet.append_row([idx] + row)

    # --- 4. END OF DAY SNAPSHOT ---
    days_to_track = ["thursday", "friday", "saturday"]
    is_late_enough = (now_est.hour == 21 and now_est.minute >= 30) or (now_est.hour > 21)
    
    if est_today in days_to_track and is_late_enough:
        try:
            day_sheet = client.open("Augusta_Masters_2026").worksheet(est_today.title())
            existing_data = day_sheet.get_all_values()
            if len(existing_data) < 2:
                day_sheet.clear()
                day_sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])
                for idx, row in enumerate(final_list, start=1):
                    day_sheet.append_row([idx] + row)
                print(f"{est_today.title()} snapshot saved.")
        except Exception as e:
            print(f"Snapshot Error: {e}")
            
if __name__ == "__main__":
    update_leaderboard()
