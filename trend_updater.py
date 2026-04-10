import requests
import json
import os
import gspread
from google.oauth2.service_account import Credentials

# --- 1. CONFIGURATION ---
# The official 2026 scoring feed URL
JSON_URL = "https://www.masters.com/en_US/scores/feeds/2026/scores.json"
SHEET_NAME = "Augusta_Masters_2026"
WORKSHEET_NAME = "TrendData"

# Roster Setup (Must match full names in the JSON exactly)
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

# Standard Pars for Augusta (Round 1 & 2)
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
def get_thru_int(thru_val):
    if thru_val == "F": return 18
    if thru_val == "Pre" or not str(thru_val).isdigit(): return 0
    return int(thru_val)

def calculate_team_score_at_hole(manager_name, hole_num, round_num, all_players_json):
    total_to_par = 0
    roster = ROSTERS[manager_name]
    
    for p_name in roster:
        p_obj = next((p for p in all_players_json if p['full_name'] == p_name), None)
        if not p_obj: continue
        
        # Start with previous rounds' performance
        for r in range(1, round_num):
            round_key = f"round{r}"
            # Use 'fantasy' field which usually contains the round's to-par total
            total_to_par += p_obj[round_key]['fantasy']
            
        # Add current round performance up to 'hole_num'
        current_round_key = f"round{round_num}"
        scores = p_obj[current_round_key]['scores'][:hole_num]
        pars = COURSE_PARS[:len(scores)]
        
        # Only add if the player has actually played these holes
        total_to_par += sum([(s - p) for s, p in zip(scores, pars) if s is not None])
            
    return int(total_to_par)

# --- 5. MAIN EXECUTION ---
def main():
    print("Starting Trend Update...")
    ws = get_worksheet()
    data = fetch_data()
    
    if not data: return
    
    all_players = data['data']['player']
    # Round is '0100' for R1, '0200' for R2, etc.
    current_round = int(data['data']['currentRound'][:2]) 
    
    # Get existing data to avoid duplicates
    existing_rows = ws.get_all_values()[1:] # Skip header
    # Create a set of "Round-Hole-Manager" strings to check against
    seen = {f"{r[3]}-{r[0]}-{r[1]}" for r in existing_rows}
    
    new_data_points = []

    for manager in ROSTERS.keys():
        # A. Find team progress (Minimum Common Hole)
        thru_values = []
        for p_name in ROSTERS[manager]:
            p_obj = next((p for p in all_players if p['full_name'] == p_name), None)
            thru_values.append(get_thru_int(p_obj['thru']) if p_obj else 0)
        
        min_hole = min(thru_values)
        
        # B. Loop through all holes from 1 to min_hole to ensure no gaps
        for h in range(1, min_hole + 1):
            key = f"{current_round}-{h}-{manager}"
            if key not in seen:
                score = calculate_team_score_at_hole(manager, h, current_round, all_players)
                new_data_points.append([h, manager, score, current_round])
                print(f"New Data: Round {current_round}, Hole {h}, {manager}: {score}")

    # C. Write new points to sheet
    if new_data_points:
        ws.append_rows(new_data_points)
        print(f"Successfully appended {len(new_data_points)} new rows.")
    else:
        print("No new hole completions detected.")

if __name__ == "__main__":
    main()