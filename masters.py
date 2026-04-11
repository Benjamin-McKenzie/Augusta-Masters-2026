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
            
            # Use <a> tag to get clean name, ignoring flags and icons
            name_link = cols[name_idx].find('a')
            if not name_link: continue
            name = name_link.get_text(strip=True).replace('(a)', '').strip()
            
            raw_score = cols[score_idx].get_text(strip=True).upper()
            thru = cols[thru_idx].get_text(strip=True)
            if not thru or thru == "--": thru = "Pre"
            
            # Score Logic
            if "CUT" in raw_score:
                # If they missed the cut, calculate to-par from the 'TOT' column
                # Augusta Par for 2 rounds is 144
                try:
                    total_strokes = int(cols[tot_idx].get_text(strip=True))
                    score = total_strokes - 144 
                except:
                    score = 20 # High fallback if math fails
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


    # --- 1. PERSISTENCE LOGIC: Get Yesterday's Baseline ---
    yesterday_scores = {}
    try:
        # Map the current day to the sheet we need for the baseline
        baseline_map = {
            "friday": "Thursday",
            "saturday": "Friday",
            "sunday": "Saturday"
        }
        target_sheet_name = baseline_map.get(est_today, "Thursday")
        
        baseline_sheet = client.open("Augusta_Masters_2026").worksheet(target_sheet_name)
        baseline_data = baseline_sheet.get_all_values()
        
        for row in baseline_data[1:]: # Skip header
            # Parse the 'Roster Breakdown' column (usually index 3)
            roster_items = row[3].split(" | ")
            for item in roster_items:
                # Format is "Player Name: Score (Thru X)"
                p_name = item.split(":")[0].strip()
                p_score_str = item.split(":")[1].split("(")[0].strip()
                yesterday_scores[p_name] = int(p_score_str)
    except Exception as e:
        print(f"Persistence Error: {e}")

    # --- 2. TREND DATA LOGIC ---
    # Keep this! It translates 'Thru' status into a number your chart can understand.
    hole_map = {p: (int(d["thru"]) if d["thru"].isdigit() else (18 if d["thru"] == "F" else 0)) 
                for p, d in stats.items()}

    try:
        trend_sheet = client.open("Augusta_Masters_2026").worksheet("TrendData")
        existing_rows = trend_sheet.get_all_values()
        
        # Calculate Current Round (Thursday=1, Friday=2, etc.)
        now_est = datetime.datetime.now(pytz.utc).astimezone(pytz.timezone("US/Eastern"))
        day_map = {"thursday": 1, "friday": 2, "saturday": 3, "sunday": 4}
        curr_round = day_map.get(now_est.strftime("%A").lower(), 1)

        for manager, roster in draft.items():
            roster_holes = [hole_map.get(p, 0) for p in roster]
            # The team "completes" a hole only when the last player on the roster finishes it
            team_hole = max(roster_holes)
            
            if team_hole > 0:
                # Use yesterday_scores as the baseline for players who haven't teed off yet today
                team_score = sum([stats.get(p, {"score": yesterday_scores.get(p, 0)})["score"] for p in roster])
                
                # Check for duplicate: Match Hole (Col A), Manager (Col B), and Round (Col D)
                # This prevents Thursday's data from blocking Friday's updates
                is_duplicate = any(
                    len(row) >= 4 and 
                    row[0] == str(team_hole) and 
                    row[1] == manager and 
                    row[3] == str(curr_round) 
                    for row in existing_rows
                )
                
                if not is_duplicate:
                    # Records: [Hole, Manager, Score, Round]
                    trend_sheet.append_row([team_hole, manager, team_score, curr_round])
                    print(f"Recorded R{curr_round} Hole {team_hole} for {manager}")

    except Exception as e:
        print(f"Trend Error: {e}")

    # --- 3. OFFICIAL STANDINGS UPDATE ---
    # --- 3. OFFICIAL STANDINGS UPDATE ---
    sheet.clear()
    est_now = datetime.datetime.now(pytz.utc).astimezone(pytz.timezone("US/Eastern")).strftime("%m/%d/%Y %I:%M %p")
    sheet.append_row([f"Last Updated: {est_now} EST"])
    sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])

    final_list = []
    for manager, roster in draft.items():
        total_team_score = 0
        breakdown_parts = []
        for p in roster:
            p_data = stats.get(p)
            
            # THE FIX: If the player exists in the live scraper, ALWAYS use their live score.
            # We only fallback to yesterday if the player is missing from the leaderboard entirely.
            if p_data:
                s = p_data["score"]
                t_label = p_data["thru"]
            else:
                s = yesterday_scores.get(p, 0)
                t_label = "N/A"
            
            total_team_score += s
            breakdown_parts.append(f"{p}: {s} ({t_label})")
        
        final_list.append([manager, total_team_score, " | ".join(breakdown_parts)])

    # Sort and write
    final_list.sort(key=lambda x: x[1])
    for idx, row in enumerate(final_list, start=1):
        sheet.append_row([idx] + row)
    # End of Day snapshot tracker/saver
    # --- Corrected End of Day snapshot tracker ---
    est_tz = pytz.timezone("US/Eastern")
    now_est = datetime.datetime.now(pytz.utc).astimezone(est_tz)
    est_today = now_est.strftime("%A").lower()
    
    days_to_track = ["thursday", "friday", "saturday"]
    if est_today in days_to_track:
        try:
            rostered_names = [p for roster in draft.values() for p in roster]
            rostered_finished = is_late_enough
            
            # Corrected time logic: Trigger if it's 9:30 PM or anytime after 9 PM
            is_late_enough = (now_est.hour == 21 and now_est.minute >= 30) or (now_est.hour > 21)
            
            if rostered_finished or is_late_enough:
                day_sheet = client.open("Augusta_Masters_2026").worksheet(est_today.title())
                
                # Check if the sheet has data (more robust than just "if not existing_rows")
                existing_data = day_sheet.get_all_values()
                if len(existing_data) < 2:  # If it's empty or only has 1 row (like headers)
                    day_sheet.clear() # Wipe anything stray
                    day_sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])
                    for idx, row in enumerate(final_list, start=1):
                        day_sheet.append_row([idx] + row)
                    print(f"{est_today.title()} snapshot saved.")
        except Exception as e:
            print(f"Snapshot Error: {e}")
            
if __name__ == "__main__":
    update_leaderboard()
