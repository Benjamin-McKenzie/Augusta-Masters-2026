import requests
import json
import os
import gspread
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

# --- 3. DATA FETCHING ---
def fetch_data():
    headers = {'User-Agent': 'Mozilla/5.0'}
    try:
        response = requests.get(JSON_URL, headers=headers)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error fetching JSON: {e}")
        return None

# --- 4. CALCULATION LOGIC ---
# --- 4. CALCULATION LOGIC ---
def calculate_team_score_at_hole(manager_name, team_progress_hole, round_num, all_players_json):
    total_to_par = 0
    roster = ROSTERS[manager_name]
    
    for p_name in roster:
        p_obj = next((p for p in all_players_json if p['full_name'] == p_name), None)
        if not p_obj: continue
        
        # 1. Add R1 and R2 final scores
        total_to_par += p_obj['round1']['fantasy']
        total_to_par += p_obj['round2']['fantasy']
            
        # 2. Add penalties for completed rounds if player was CUT
        is_cut = p_obj.get('pos') == 'CUT'
        if is_cut:
            if round_num >= 3: total_to_par += 8 # Sat Penalty
            if round_num == 4: total_to_par += 8 # Sun Penalty
        
        # 3. Add current round live progress (only for active players)
        if not is_cut and round_num >= 3:
            r_scores = p_obj[f"round{round_num}"]['scores']
            played_indices = [i for i, s in enumerate(r_scores) if s is not None]
            relevant_indices = played_indices[:team_progress_hole]
            for idx in relevant_indices:
                total_to_par += (r_scores[idx] - COURSE_PARS[idx])
            
    return int(total_to_par)

# --- 5. MAIN EXECUTION ---
def main():
    print("Starting Trend Update...")
    ws = get_worksheet()
    data = fetch_data()
    
    if not data: return
    
    all_players = data['data']['player']
    
    # *** CHANGE 2: SMART ROUND DETECTION ***
    # This ignores the header and checks what players are actually doing
    if all_players[0]['round4']['roundStatus'] != 'Pre': current_round = 4
    elif all_players[0]['round3']['roundStatus'] != 'Pre': current_round = 3
    elif all_players[0]['round2']['roundStatus'] != 'Pre': current_round = 2
    else: current_round = 1
    
    print(f"Detected Active Round: {current_round}")
    
    existing_rows = ws.get_all_values()[1:]
    seen = {f"{r[3]}-{r[0]}-{r[1]}" for r in existing_rows}
    
    new_data_points = []

    for manager in ROSTERS.keys():
        thru_values = []
        for p_name in ROSTERS[manager]:
            p_obj = next((p for p in all_players if p['full_name'] == p_name), None)
            thru = get_thru_int(p_obj['thru']) if p_obj else 0
            
            # THE CUT FIX: If player is CUT, treat them as Thru 18 for Saturday/Sunday
            if current_round >= 3 and p_obj and p_obj.get('pos') == 'CUT':
                thru = 18
            thru_values.append(thru)
        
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
        print("No new hole completions detected.")

if __name__ == "__main__":
    main()
