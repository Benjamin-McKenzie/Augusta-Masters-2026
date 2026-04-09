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
    player_data = {} # Renamed for clarity: stores score AND thru
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table', {'class': 'Table'})
        
        for row in table.find_all('tr')[1:]:
            cols = row.find_all('td')
            if len(cols) < 5: continue # Ensure we have enough columns for 'Thru'
            
            name = cols[1].text.strip().replace('(a)', '').strip()
            raw_score = cols[2].text.strip().upper()
            thru = cols[4].text.strip() # Index 4 is the 'THRU' column
            
            # 1. Handle Score Logic (same as before)
            if "CUT" in raw_score: score = 80
            elif raw_score == "E": score = 0
            else:
                try:
                    clean_score = raw_score.replace('+', '').replace('−', '-').replace('–', '-')
                    score = int(clean_score)
                except ValueError: score = 0 
            
            # 2. Store both values in a sub-dictionary
            player_data[name] = {"score": score, "thru": thru}
            
        return player_data
    except Exception as e:
        print(f"Scraper Error: {e}")
        return {}

def update_leaderboard():
    # Draft picks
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

    sheet.clear()
    utc_now = datetime.datetime.now(pytz.utc)
    est_tz = pytz.timezone("US/Eastern") 
    est_now = utc_now.astimezone(est_tz).strftime("%m/%d/%Y %I:%M %p")

    sheet.append_row([f"Last Updated: {est_now} EST"])
    sheet.append_row(["Rank", "Name", "Total Score", "Roster Breakdown"])

    for manager, roster in draft.items():
        total_team_score = 0
        breakdown_parts = []
        
        for p in roster:
            # Fallback if player name doesn't match ESPN exactly
            p_data = stats.get(p, {"score": 0, "thru": "N/A"})
            score = p_data["score"]
            thru = p_data["thru"]
            
            # Format the 'Thru' display
            # If it's a number, make it 'Thru 4'. If it's 'F' or a time '10:45 AM', leave it.
            thru_label = f"Thru {thru}" if thru.isdigit() else thru
            
            total_team_score += score
            breakdown_parts.append(f"{p}: {score} ({thru_label})")
        
        breakdown_string = " | ".join(breakdown_parts)
        final_list.append([manager, total_team_score, breakdown_string])

    final_list.sort(key=lambda x: x[1])

    for idx, row in enumerate(final_list, start=1):
        sheet.append_row([idx] + row)
    print(f"Leaderboard updated at {est_now}")

if __name__ == "__main__":
    update_leaderboard()
