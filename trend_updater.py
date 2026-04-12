import requests
import json
import os
import gspread
import pytz
import datetime
from google.oauth2.service_account import Credentials

# --- 1. CONFIGURATION ---
JSON_URL = "https://www.masters.com/en_US/scores/feeds/2026/scores.json"
SHEET_NAME = "Augusta_Masters_2026"
WORKSHEET_NAME = "TrendData"

ROSTERS = {
    "Shane": ["Scottie Scheffler", "Patrick Cantlay", "Shane Lowry", "Sungjae Im"],
    "Erik": ["Xander Schauffele", "Jordan Spieth", "Chris Gotterup", "Sepp Straka"],
    "Shorts": ["Bryson DeChambeau", "Collin Morikawa", "Akshay Bhatia", "Jacob Bridgeman"],
    "KT": ["Jon Rahm", "Patrick Reed", "Si Woo Kim", "Nicolai Højgaard"],
    "Charles": ["Ludvig Åberg", "Hideki Matsuyama", "Min Woo Lee", "Maverick McNealy"],
    "AF": ["Cameron Young", "Justin Rose", "Corey Conners", "Adam Scott"],
    "Jimbo": ["Rory McIlroy", "Robert MacIntyre", "Brooks Koepka", "Russell Henley"],
    "Zach": ["Tommy Fleetwood", "Matt Fitzpatrick", "Viktor Hovland", "Justin Thomas"]
}

COURSE_PARS = [4,5,4,3,4,3,4,5,4,4,4,3,5,4,5,3,4,4]

# --- 2. AUTHENTICATION ---
def get_worksheet():
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    creds_json = json.loads(os.environ["GCP_CREDS"])
    creds = Credentials.from_service_account_info(creds_json, scopes=scope)
    client = gspread.authorize(creds)
    return client.open(SHEET_NAME).worksheet(WORKSHEET_NAME)

# --- 3. HELPER FUNCTIONS ---
def get_thru_int(thru_val):
    if thru_val == "F": return 18
    if thru_val == "Pre" or not str(thru_val).isdigit(): return 0
    return int(thru_val)

def fetch_data():
    headers = {'User-Agent': 'Mozilla/5.0'}
    try:
        response = requests.get(JSON_URL, headers=headers)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error fetching JSON: {e}")
        return None

def calculate_team_score_at_hole(manager_name, team_progress_hole, round_num, all_players_json):
    total_to_par = 0
    roster = ROSTERS[manager_name]
    
    for p_name in roster:
        p_obj = next((p for p in all_players_json if p['full_name'] == p_name), None)
        if not p_obj: continue
        
        # 1. Add final to-par scores from Round 1 and Round 2
        total_to_par += p_obj['round1']['fantasy']
        total_to_par += p_obj['round2']['fantasy']

        if round_num == 4:
            total_to_par += p_obj['round3']['fantasy']
            
        # 2. Add penalties for CUT players (+8 per round for Sat/Sun)
        is_cut = p_obj.get('status') == 'C' or p_obj.get('pos') == 'CUT'
        if is_cut:
            if round_num >= 3: total_to_par += 8 # Saturday
            if round_num == 4: total_to_par += 8 # Sunday
        
        # 3. Add live weekend progress for ACTIVE players
        if not is_cut and round_num >= 3:
            r_scores = p_obj[f"round{round_num}"]['scores']
            played_indices = [i for i, s in enumerate(r_scores) if s is not None]
            relevant_indices = played_indices[:team_progress_hole]
            for idx in relevant_indices:
                total_to_par += (r_scores[idx] - COURSE_PARS[idx])
            
    return int(total_to_par)

# --- 4. MAIN EXECUTION ---
def main():
    print("Starting Trend Update...")
    ws = get_worksheet()
    data = fetch_data()
    if not data: return
    
    all_players = data['data']['player']
    
    # --- TIME LOGIC: Sync with masters.py ---
    now_est = datetime.datetime.now(pytz.utc).astimezone(pytz.timezone("US/Eastern"))
    est_today = now_est.strftime("%A").lower()
    day_map = {"thursday": 1, "friday": 2, "saturday": 3, "sunday": 4}
    current_round = day_map.get(est_today, 1)
    
    print(f"Detected Round: {current_round}")
    
    existing_rows = ws.get_all_values()[1:]
    seen = {f"{r[3]}-{r[0]}-{r[1]}" for r in existing_rows}
    new_data_points = []

    for manager in ROSTERS.keys():
        thru_values = []
        for p_name in ROSTERS[manager]:
            p_obj = next((p for p in all_players if p['full_name'] == p_name), None)
            if not p_obj:
                thru_values.append(0)
                continue

            # NEW SAFEGUARD: Check if the player has actually started TODAY's round
            # round_num is 4 on Sunday
            p_round_status = p_obj[f"round{current_round}"]["roundStatus"]
            
            if p_round_status == "Pre":
                # They haven't started Sunday yet, ignore leftover "F" from Saturday
                thru = 0
            else:
                thru = get_thru_int(p_obj['thru'])
            
            # Weekend Fix: Cut players are treated as 'Finished' (18) for progress
            # but only if at least one person on the team has started their day
            is_cut = p_obj.get('status') == 'C' or p_obj.get('pos') == 'CUT'
            if current_round >= 3 and is_cut:
                thru = 18
            
            thru_values.append(thru)
        
        # Check if the team has actually started any Sunday holes
        # If the whole team is "Pre", min_hole will be 0 and no data is written
        min_hole = min(thru_values)
        for h in range(1, min_hole + 1):
            key = f"{current_round}-{h}-{manager}"
            if key not in seen:
                score = calculate_team_score_at_hole(manager, h, current_round, all_players)
                new_data_points.append([h, manager, score, current_round])
                print(f"New Data: Round {current_round}, Hole {h}, {manager}: {score}")

    if new_data_points:
        ws.append_rows(new_data_points)
        print(f"Successfully appended {len(new_data_points)} new rows.")
    else:
        print("Waiting for team members to complete a new hole.")

if __name__ == "__main__":
    main()
