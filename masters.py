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
        
        for row in table.find_all('tr')[1:]:
            cols = row.find_all('td')
            # Using your original working index check
            if len(cols) < 4: continue 
            
            # REVERTED TO YOUR WORKING INDICES: 2 for Name, 3 for Score
            name = cols[2].text.strip().replace('(a)', '').strip()
            raw_score = cols[3].text.strip().upper()
            
            # THRU is at Index 5 if Name is 2 and Score is 3
            thru = cols[5].text.strip() if len(cols) > 5 else "N/A"
            if not thru or thru == "--": thru = "Pre"
            
            # Score Logic
            if "CUT" in raw_score: 
                score = 80
            elif raw_score in ["E", "PAR", "EVEN"]:
                score = 0
            else:
                try:
                    # Standardize hyphens so int() works for negative scores
                    clean_score = raw_score.replace('+', '').replace('−', '-').replace('–', '-')
                    score = int(clean_score)
                except:
                    # Fallback for players who haven't teed off yet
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

    # 1. Logic to convert 'thru' string to a numeric hole 
    hole_map = {}
    for p_name, p_data in stats.items():
        t = p_data["thru"]
        if t == "F":
            h = 18
        elif t.isdigit():
            h = int(t)
        else:
            h = 0 # Tee times/Pre-round
        hole_map[p_name] = h

    # 2. Update TrendData using the hole-by-hole trigger
    try:
        trend_sheet = client.open("Augusta_Masters_2026").worksheet("TrendData")
    
        for manager, roster in draft.items():
            # Get the holes completed for everyone on the roster
            roster_holes = [hole_map.get(p, 0) for p in roster]
            # The team has officially 'completed' the minimum hole shared by all members
            team_hole = min(roster_holes)
        
            if team_hole > 0:
                # Calculate the team's total score at this moment
                team_score = sum([stats.get(p, {"score": 0})["score"] for p in roster])
            
                # Check if this specific Hole/Manager data point already exists 
                # to prevent duplicate rows every 5 minutes
                existing_data = trend_sheet.get_all_values()
                is_duplicate = any(row[0] == str(team_hole) and row[1] == manager for row in existing_data)
            
                if not is_duplicate:
                    # Store as: [Hole, Manager, Score]
                    trend_sheet.append_row([team_hole, manager, team_score])
                    print(f"Recorded Hole {team_hole} for {manager}")

    except Exception as e:
        print(f"Trend Error: {e}")

    sheet.clear()
    est_now = datetime.datetime.now(pytz.utc).astimezone(pytz.timezone("US/Eastern")).strftime("%m/%d/%Y %I:%M %p")

    sheet.append_row([f"Last Updated: {est_now} EST"])
    sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])

    final_list = []
    for manager, roster in draft.items():
        total_team_score = 0
        breakdown_parts = []
        
        for p in roster:
            # Match against the new dictionary format
            p_data = stats.get(p)
            
            if p_data:
                s = p_data["score"]
                t = p_data["thru"]
                # Display "Thru X" for numbers, otherwise show the text (like Tee Times)
                t_label = f"Thru {t}" if t.isdigit() else t
            else:
                s = 0
                t_label = "N/A"
            
            total_team_score += s
            breakdown_parts.append(f"{p}: {s} ({t_label})")
        
        breakdown_string = " | ".join(breakdown_parts)
        final_list.append([manager, total_team_score, breakdown_string])

    # Sort by total score
    final_list.sort(key=lambda x: x[1])

    for idx, row in enumerate(final_list, start=1):
        sheet.append_row([idx] + row)
    print(f"Leaderboard updated at {est_now}")

    # End of Day snapshot tracker/saver
    # --- Corrected End of Day snapshot tracker ---
    est_tz = pytz.timezone("US/Eastern")
    now_est = datetime.datetime.now(pytz.utc).astimezone(est_tz)
    est_today = now_est.strftime("%A").lower()
    
    days_to_track = ["thursday", "friday", "saturday"]
    if est_today in days_to_track:
        try:
            rostered_names = [p for roster in draft.values() for p in roster]
            rostered_finished = all(stats.get(p, {}).get('thru') == 'F' for p in rostered_names)
            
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
