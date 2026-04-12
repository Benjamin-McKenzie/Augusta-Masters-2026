import streamlit as st
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials
import json
import os
import altair as alt
from streamlit_autorefresh import st_autorefresh

# 1 -  Page Config
st.set_page_config(page_title="2026 Augusta Masters Draft", page_icon="⛳", layout="wide")
# mobile fix - prevents zooming on page - allows graph zooming
st.markdown(
    """
    <style>
    .stVegaLite {
        touch-action: pan-y !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# Global variables
SCOPE = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]

# Auto refresh every 1 minute to catch the latest scraper updates
st_autorefresh(interval=1 * 60 * 1000, key="datarefresh")

# 2 - Authentication and data fetching
@st.cache_data(ttl=60) # fetches every minute from sheet
def get_data():
    creds_json = json.loads(os.environ["GCP_CREDS"])
    creds = Credentials.from_service_account_info(creds_json, scopes=SCOPE)
    client = gspread.authorize(creds)
    
    sheet = client.open("Augusta_Masters_2026").sheet1
    data = sheet.get_all_values()
    
    # First row: timestamp | Second row: headers | Rest: data
    timestamp = data[0][0]
    df = pd.DataFrame(data[2:], columns=data[1])
    
    # Convert to numeric so sorting and math work correctly
    df["Total Score"] = pd.to_numeric(df["Total Score"])
    return df, timestamp

# Helper function to load historical tabs
@st.cache_data(ttl=60) # long cache 
def get_historical_data(day_name):
    try:
        creds_json = json.loads(os.environ["GCP_CREDS"])
        creds = Credentials.from_service_account_info(creds_json, scopes=SCOPE)
        client = gspread.authorize(creds)
        sheet = client.open("Augusta_Masters_2026").worksheet(day_name)
        data = sheet.get_all_values()
        if len(data) > 1:
            return pd.DataFrame(data[1:], columns=data[0])
        return None
    except:
        return None

# 3 - Style
def apply_masters_colors(val):
    if val < 0:
        return 'color: #B22222; font-weight: bold;' # Augusta Red
    else:
        return 'color: #006747;' # Masters Green

# Dashboard interface
try:
    df, last_updated = get_data()

    # Header and metrics
    st.title("2026 Augusta Masters Draft")
    st.caption(f"{last_updated}")

    col1, col2, col3 = st.columns(3)
    leader = df.iloc[0]
    
    with col1:
        st.metric("Current Leader", leader["Name"], f"{leader['Total Score']} To Par")
    with col2:
        st.metric("Field Average", f"{round(df['Total Score'].mean(), 1)}")
    with col3:
        st.metric("Total Participants", len(df))

    st.divider()

    # -Official standigns table
    st.subheader("Official Standings")
    styled_df = df.style.map(apply_masters_colors, subset=['Total Score'])
    st.dataframe(styled_df, use_container_width=True, hide_index=True)

    # Score dist horizontal bar chart
    st.subheader("Score Distribution")
    min_score = int(df['Total Score'].min()) - 1
    max_score = int(df['Total Score'].max()) + 1

    chart = alt.Chart(df).mark_bar().encode(
        x=alt.X(
            'Total Score:Q',
            title="Score",
            scale=alt.Scale(domain=[min_score, max_score]), 
            axis=alt.Axis(tickMinStep=1, format='d')
        ),
        y=alt.Y('Name:N', sort='x', title="Participant"),
        color=alt.condition(
            alt.datum['Total Score'] < 0,
            alt.value('#B22222'), # Red
            alt.value('#006747')  # Green
        ),
        tooltip=['Name', 'Total Score', 'Roster Breakdown']
    ).properties(height=400)

    st.altair_chart(chart, use_container_width=True)

    
    # Trend line progress tracker
    st.divider()
    st.subheader("Tournament Progress")

    @st.cache_data(ttl=60)
    def get_trend_data():
        try:
            creds_json = json.loads(os.environ["GCP_CREDS"])
            creds = Credentials.from_service_account_info(creds_json, scopes=SCOPE)
            client = gspread.authorize(creds)
            t_sheet = client.open("Augusta_Masters_2026").worksheet("TrendData")
            t_data = t_sheet.get_all_values()
            if len(t_data) > 1:
                # 4 column in sheet
                return pd.DataFrame(t_data[1:], columns=t_data[0])
            return None
        except:
            return None

    trend_df = get_trend_data()

    if trend_df is not None:
        trend_df["Hole"] = pd.to_numeric(trend_df["Hole"])
        trend_df["Score"] = pd.to_numeric(trend_df["Score"])
        trend_df["Round"] = pd.to_numeric(trend_df["Round"])
        trend_df["Tournament Hole"] = (trend_df["Round"] - 1) * 18 + trend_df["Hole"]

       
        # Calculate 
        trend_df["Tournament Hole"] = (trend_df["Round"] - 1) * 18 + trend_df["Hole"]
        trend_df = trend_df.sort_values("Tournament Hole")
        
        min_y = trend_df["Score"].min() - 2
        max_y = trend_df["Score"].max() + 2
        
        # Allows zooming/panning on both X and Y
    
        zoom_both_axes = alt.selection_interval(bind='scales', clear=True)
    
        # Line chart
        trend_chart = alt.Chart(trend_df).mark_line(point=True, size=3).encode(
            x=alt.X(
                'Tournament Hole:Q', 
                title="Tournament Hole", 
                scale=alt.Scale(domain=[0, 74], nice=False), # Starts at 0 to avoid negatives
                axis=alt.Axis(tickMinStep=1, format='d', grid=True)
            ),
            y=alt.Y('Score:Q', title="Total To Par", scale=alt.Scale(reverse=True, domain=[min_y, max_y], zero=False)),
            # FIX: Move legend to bottom for better mobile visibility
            color=alt.Color(
                'Manager:N', 
                legend=alt.Legend(
                    orient='bottom', # Moves legend below the chart
                    title="Manager",
                    columns=8        # Distributes names across 4 columns to save vertical space
                )
            ),
            tooltip=['Round', 'Hole', 'Manager', 'Score']
        ).properties(height=500).add_params(zoom_both_axes)

        # vert lines for separators for round - add labels later
        markers = pd.DataFrame({
            'x': [18.5, 36.5, 54.5],
            'label': ['Round 2 Start', 'Round 3 Start', 'Round 4 Start']
        })

        rules = alt.Chart(markers).mark_rule(color='white', strokeDash=[5,5], opacity=0.5, size=2).encode(x='x:Q')
        labels = alt.Chart(markers).mark_text(align='left', dx=5, dy=-230, color='white', fontWeight='bold').encode(x='x:Q', text='label:N')

        st.altair_chart(trend_chart + rules + labels, use_container_width=True)
    else:
        st.info("You fucked up - check connection - probably missing data")


    # End of day tracking
    st.divider()
    st.subheader("End of Day Results")

    h_col1, h_col2, h_col3 = st.columns(3)
    days = [("Thursday", h_col1), ("Friday", h_col2), ("Saturday", h_col3)]

    for day_name, col in days:
        hist_df = get_historical_data(day_name)
        with col:
            st.write(f"### {day_name}")
            if hist_df is not None:
                hist_df["Total Score"] = pd.to_numeric(hist_df["Total Score"])
                h_chart = alt.Chart(hist_df).mark_bar().encode(
                    x=alt.X('Total Score:Q', title=None, axis=alt.Axis(tickMinStep=1, format='d')),
                    y=alt.Y('Name:N', sort='x', title=None),
                    color=alt.condition(
                        alt.datum['Total Score'] < 0,
                        alt.value('#B22222'),
                        alt.value('#006747')
                    )
                ).properties(height=250)
                st.altair_chart(h_chart, use_container_width=True)
            else:
                st.info(f"Waiting for {day_name} results...")

    # Roster Breakdown
    with st.expander("View Roster Breakdowns"):
        for index, row in df.iterrows():
            st.markdown(f"### {row['Name']}")
# breaks the one long line at the | so the breakdown is clearer
            individual_players = row['Roster Breakdown'].split(" | ")
            for player_entry in individual_players:
                st.markdown(f"- {player_entry}")

except Exception as e:
    st.error("Waiting for live data...")
    st.info("Check your GitHub Actions logs if this message persists.")
    # st.write(e) # Uncomment to debug
