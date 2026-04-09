import streamlit as st
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials
import json
import os
import altair as alt
from streamlit_autorefresh import st_autorefresh

# 1. Page Config
st.set_page_config(page_title="2026 Augusta Masters Draft", page_icon = "⛳", layout="wide")

# Auto-refresh every 5 minutes
st_autorefresh(interval=5 * 60 * 1000, key="datarefresh")

# 2. Authentication
def get_data():
    # Use the same secret as your scraper
    creds_json = json.loads(os.environ["GCP_CREDS"])
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    creds = Credentials.from_service_account_info(creds_json, scopes=scope)
    client = gspread.authorize(creds)
    
    sheet = client.open("Augusta_Masters_2026").sheet1
    data = sheet.get_all_values()
    
    # The first row is the timestamp
    timestamp = data[0][0]
    # The second row is headers, the rest is data
    df = pd.DataFrame(data[2:], columns=data[1])
    df["Total Score"] = pd.to_numeric(df["Total Score"])
    return df, timestamp

try:
    df, last_updated = get_data()

    # 3. Header & Metrics
    st.title("2026 Augusta Masters Draft Leaderboard")
    st.caption(f"{last_updated}")

    col1, col2, col3 = st.columns(3)
    leader = df.iloc[0]
    
    with col1:
        st.metric("Current Leader", leader["Name"], f"{leader['Total Score']} To Par", delta_color="inverse")
    with col2:
        st.metric("Field Average", f"{round(df['Total Score'].mean(), 1)}")
    with col3:
        st.metric("Total Participants", len(df))

    st.divider()

    # 4. Main Leaderboard Table
    st.subheader("Official Standings")
    
    # Styling the dataframe for a professional look
    def color_scores(val):
        color = 'red' if val < 0 else 'black'
        return f'color: {color}'

    styled_df = df.style.applymap(color_scores, subset=['Total Score'])
    st.table(styled_df)

    # 5. Visual Analysis
    st.subheader("Score Distribution")
    
    chart = alt.Chart(df).mark_bar().encode(
        x=alt.X('Total Score:Q', title="Score (Lower is Better)"),
        y=alt.Y('Name:N', sort='x', title="Participant"),
        color=alt.condition(
            alt.datum['Total Score'] <= 0,
            alt.value('#006747'), # Masters Green
            alt.value('#808080')  # Grey for over par
        )
    ).properties(height=400)

    st.altair_chart(chart, use_container_width=True)

    # 6. Roster Deep Dive
    with st.expander("View Detailed Roster Breakdowns"):
        for index, row in df.iterrows():
            st.write(f"**{row['Name']}**")
            st.info(row['Roster Breakdown'])

except Exception as e:
    st.error("Waiting for live data...")
    st.info("Ensure your GitHub Action has run at least once to populate the Google Sheet.")
