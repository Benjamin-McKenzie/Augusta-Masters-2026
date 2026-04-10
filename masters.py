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

    # --- 1. IMPROVED PERSISTENCE LOGIC ---
    # First, try to get scores from Sheet1
    previous_standings = {}
    try:
        existing_rows = sheet.get_all_values()
        if len(existing_rows) > 2:
            for row in existing_rows[2:]: 
                parts = row[3].split(" | ")
                for part in parts:
                    p_name = part.split(":")[0].strip()
                    p_score = int(part.split(":")[1].split("(")[0].strip())
                    previous_standings[p_name] = p_score
    except:
        pass

    # FALLBACK: If Sheet1 was empty/zeros, pull from the Thursday tab
    if not previous_standings or all(v == 0 for v in previous_standings.values()):
        try:
            thurs_sheet = client.open("Augusta_Masters_2026").worksheet("Thursday")
            thurs_data = thurs_sheet.get_all_values()
            for row in thurs_data[1:]: # Skip "Rank, Name..." header
                parts = row[3].split(" | ")
                for part in parts:
                    p_name = part.split(":")[0].strip()
                    p_score = int(part.split(":")[1].split("(")[0].strip())
                    previous_standings[p_name] = p_score
        except:
            # Absolute fallback to 0
            previous_standings = {p: 0 for roster in draft.values() for p in roster}

    # --- 2. HOLE MAPPING & TRENDS (Unchanged) ---
    hole_map = {p: (int(d["thru"]) if d["thru"].isdigit() else (18 if d["thru"] == "F" else 0)) 
                for p, d in stats.items()}
    
    try:
        trend_sheet = client.open("Augusta_Masters_2026").worksheet("TrendData")
        existing_trend = trend_sheet.get_all_values()
        for manager, roster in draft.items():
            team_hole = min([hole_map.get(p, 0) for p in roster])
            if team_hole > 0:
                team_score = sum([stats.get(p, {"score": previous_standings.get(p, 0)})["score"] for p in roster])
                if not any(row[0] == str(team_hole) and row[1] == manager for row in existing_trend):
                    trend_sheet.append_row([team_hole, manager, team_score])
    except:
        pass

    # --- 3. REVERT TO TEE TIMES & UPDATE LIVE STANDINGS ---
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
            
            # If the player is on the course or finished, use live score
            if p_data and (p_data["thru"].isdigit() or p_data["thru"] == "F"):
                s = p_data["score"]
                t_label = f"Thru {p_data['thru']}" if p_data['thru'].isdigit() else "F"
            else:
                # REVERTED: Use the actual scraped value (tee time) instead of "Yet to Tee Off"
                s = previous_standings.get(p, 0)
                t_label = p_data["thru"] if p_data else "N/A"
            
            total_team_score += s
            breakdown_parts.append(f"{p}: {s} ({t_label})")
        
        final_list.append([manager, total_team_score, " | ".join(breakdown_parts)])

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
