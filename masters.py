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
            # Check for at least 3 columns (Pos, Player, Score)
            if len(cols) < 3: continue 
            
            name = cols[1].text.strip().replace('(a)', '').strip()
            raw_score = cols[2].text.strip().upper()
            
            # Safely grab Thru if it exists (usually Index 4)
            thru = cols[4].text.strip() if len(cols) > 4 else "N/A"
            
            # Score Logic
            if "CUT" in raw_score: score = 80
            elif raw_score == "E": score = 0
            else:
                try:
                    clean_score = raw_score.replace('+', '').replace('−', '-').replace('–', '-')
                    score = int(clean_score)
                except: score = 0 
            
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

    final_list = []
    for manager, roster in draft.items():
        total_team_score = 0
        breakdown_parts = []
        
        for p in roster:
            # Safely get the dict for this player
            p_stats = stats.get(p)
            
            if p_stats:
                s = p_stats.get("score", 0)
                t = str(p_stats.get("thru", "N/A"))
                
                # Format 'Thru' label
                if t.isdigit():
                    t_label = f"Thru {t}"
                elif t == "F":
                    t_label = "Finished"
                else:
                    t_label = t
            else:
                # Fallback if player name in draft doesn't match ESPN
                s = 0
                t_label = "N/A"
            
            total_team_score += s
            breakdown_parts.append(f"{p}: {s} ({t_label})")
        
        breakdown_string = " | ".join(breakdown_parts)
        final_list.append([manager, total_team_score, breakdown_string])

    # Re-sort based on the numeric team score
    final_list.sort(key=lambda x: x[1])

    for idx, row in enumerate(final_list, start=1):
        sheet.append_row([idx] + row)
    print(f"Leaderboard updated at {est_now}")

if __name__ == "__main__":
    update_leaderboard()
