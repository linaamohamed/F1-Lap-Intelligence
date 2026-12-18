"""
F1 LAP INTELLIGENCE — "Pit Wall" edition (Streamlit + Plotly, aggregations in PySpark)

Run:  streamlit run dashboard.py
Every chart and KPI is computed by a PySpark aggregation over the cleaned lap table;
only the small aggregated result is converted to pandas for plotting.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from pyspark.sql import DataFrame, Window as W  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

from f1lab.pipeline import (COMPOUND_COLORS, COMPETITIVE, DRY_COMPOUNDS, OUTPUT_DIR,  # noqa: E402
                            TEAM_COLORS, get_spark, load_clean)

# --------------------------------------------------------------------------- #
# Page & theme
# --------------------------------------------------------------------------- #
st.set_page_config(page_title="F1 Lap Intelligence", page_icon="🏎️", layout="wide",
                   initial_sidebar_state="expanded")

RED, BG, PANEL, GRID, TXT, MUTED = "#E10600", "#08080C", "#15151E", "#26263A", "#F4F4F8", "#9A9AB0"
SEG_COLORS = {"Push (≤3%)": "#E10600", "Managed (3–7%)": "#FF8A3D", "Off-pace (>7%)": "#6B6B80",
              "Pit": "#27F4D2", "Neutralised": "#FFD12E", "Invalid/Outlier": "#3A3A4A"}
COND_COLORS = {"Green": "#2BD67B", "Yellow": "#FFD12E", "VSC": "#FF8A3D", "Safety Car": "#FF5A1F", "Red Flag": "#E10600"}
CHART_CFG = {"displayModeBar": False}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Titillium+Web:ital,wght@0,300;0,400;0,600;0,700;0,900;1,700;1,900&display=swap');
html, body, [class*="css"], .stMarkdown, p, span, label, div, input, button { font-family: 'Titillium Web', sans-serif; }
.stApp {
  background:
    radial-gradient(900px 420px at 0% 0%, rgba(225,6,0,.17), transparent 60%),
    radial-gradient(800px 520px at 100% 100%, rgba(225,6,0,.07), transparent 60%),
    #08080C;
  color: #F4F4F8;
}
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 1rem; padding-bottom: 2.5rem; max-width: 1560px; }

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] { background: linear-gradient(180deg,#121219 0%,#09090D 100%); border-right: 1px solid #1E1E2C; }
section[data-testid="stSidebar"] * { color: #F4F4F8; }
section[data-testid="stSidebar"] label p { font-size: .74rem; letter-spacing: 1.2px; text-transform: uppercase; color: #9A9AB0 !important; }
.brand { display:flex; align-items:center; gap:12px; margin: 4px 0 18px 0; }
.brand .mark { display:flex; gap:4px; }
.brand .mark i { display:block; width:9px; height:30px; background:#E10600; transform: skewX(-24deg); border-radius:2px; box-shadow: 0 0 14px rgba(225,6,0,.6); }
.brand .bt { font-size: 1.45rem; font-weight: 900; font-style: italic; letter-spacing: .5px; line-height: 1; }
.brand .bt span { color: #E10600; }
.brand .bs { font-size: .78rem; color: #9A9AB0; margin-top: 2px; }
.side-h { font-size:.7rem; letter-spacing:1.6px; color:#6E6E86; text-transform:uppercase; margin: 14px 0 6px 2px; font-weight:700; }

/* nav radio -> menu buttons */
section[data-testid="stSidebar"] div[role="radiogroup"] { gap: 4px; display:flex; flex-direction:column; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label { width: 100%; padding: 10px 14px; border-radius: 12px; margin: 0;
  background: transparent; transition: background .15s ease, transform .15s ease; cursor: pointer; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover { background: rgba(255,255,255,.05); transform: translateX(2px); }
section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
  background: linear-gradient(90deg,#E10600,#9E0400); box-shadow: 0 8px 22px rgba(225,6,0,.35); }
section[data-testid="stSidebar"] div[role="radiogroup"] > label > div:first-of-type { display: none; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label p { font-size: .95rem !important; text-transform: none !important;
  letter-spacing: .3px !important; color: #E8E8F0 !important; font-weight: 600; }
/* newer Streamlit (≥1.4x) wraps each option differently — same menu-button look */
section[data-testid="stSidebar"] div[role="radiogroup"] > div { display:flex; flex-direction:column; gap:4px; width:100%; }
section[data-testid="stSidebar"] label[data-testid="stRadioOption"] { width:100%; padding:10px 14px; border-radius:12px; margin:0; cursor:pointer;
  transition: background .15s ease, transform .15s ease; }
section[data-testid="stSidebar"] label[data-testid="stRadioOption"]:hover { background: rgba(255,255,255,.05); transform: translateX(2px); }
section[data-testid="stSidebar"] label[data-testid="stRadioOption"]:has(input:checked) { background: linear-gradient(90deg,#E10600,#9E0400); box-shadow: 0 8px 22px rgba(225,6,0,.35); }
section[data-testid="stSidebar"] label[data-testid="stRadioOption"]:has(> span > input) > div > div:first-child { display:none; }
section[data-testid="stSidebar"] label[data-testid="stRadioOption"] p { font-size:.95rem !important; text-transform:none !important; letter-spacing:.3px !important; color:#E8E8F0 !important; font-weight:600; }
.side-card { margin-top: 16px; padding: 14px; border-radius: 14px; background: linear-gradient(150deg,#1C1C27,#111118);
  border: 1px solid #26263A; display:flex; gap:12px; align-items:center; }
.side-card .t { font-size:.72rem; color:#9A9AB0; text-transform:uppercase; letter-spacing:1px; }
.side-card .g { font-weight:700; font-size:1rem; line-height:1.2; }
.side-card .w { font-size:.8rem; color:#FFD12E; }

/* widgets */
div[data-baseweb="select"] > div { background: #15151E !important; border-color: #2A2A3E !important; border-radius: 10px !important; }
span[data-baseweb="tag"] { background: #E10600 !important; border-radius: 6px !important; }
div[data-baseweb="popover"] li { font-family: 'Titillium Web', sans-serif; }

/* ---------- panels (bordered containers that hold a header) ---------- */
.pmark { display: none; }
div[data-testid="stVerticalBlockBorderWrapper"]:has(.pmark):not(:has(div[data-testid="stVerticalBlockBorderWrapper"] .pmark)),
div[data-testid="stVerticalBlock"]:has(.pmark):not(:has(div[data-testid="stVerticalBlock"] .pmark)):not(div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stVerticalBlock"]) {
  background: linear-gradient(165deg, rgba(27,27,38,.95) 0%, rgba(13,13,19,.95) 100%) !important;
  border: 1px solid #24243A !important; border-radius: 18px !important;
  box-shadow: 0 14px 34px rgba(0,0,0,.38); padding: 16px 18px !important;
}
.ph { display:flex; align-items:center; justify-content:space-between; gap: 10px; }
.ph-r { color:#9A9AB0; font-size:.8rem; }
.sec { font-size: 1.22rem; font-weight: 900; font-style: italic; text-transform: uppercase; letter-spacing: .6px; color: #fff; line-height: 1.1; }
.sl { color: #E10600; font-weight: 900; font-style: italic; letter-spacing: -2px; margin-right: 10px; }
.note { color: #9A9AB0; font-size: .82rem; margin-top: 2px; margin-bottom: 4px; }

/* ---------- top bar ---------- */
.topbar { display:flex; align-items:center; gap: 14px; margin-bottom: 14px; flex-wrap: wrap; }
.pill-live { display:inline-flex; align-items:center; gap:8px; padding: 6px 16px; border-radius: 999px; background: #E10600;
  font-weight: 700; letter-spacing: 1px; font-size: .82rem; color:#fff; box-shadow: 0 6px 20px rgba(225,6,0,.4); }
.pill-live i { width:8px; height:8px; border-radius:50%; background:#fff; animation: blink 1.4s infinite; }
@keyframes blink { 50% { opacity: .25; } }
.tb-gp { font-size: 1.2rem; font-weight: 600; color:#fff; }
.tb-sp { flex: 1; }
.tb-chip { display:inline-flex; align-items:center; gap:8px; padding: 7px 14px; border-radius: 12px; background: rgba(21,21,30,.85);
  border: 1px solid #26263A; color:#D8D8E4; font-size:.86rem; }

/* ---------- hero ---------- */
.hero { position: relative; overflow: hidden; border-radius: 22px; min-height: 330px; margin-bottom: 16px;
  background: linear-gradient(110deg, #0E0E14 0%, #140406 45%, #0B0B10 100%); border: 1px solid rgba(225,6,0,.28);
  box-shadow: 0 18px 50px rgba(225,6,0,.12); }
.hero-art { position:absolute; inset: 0 0 0 30%; -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 30%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 30%); }
.hero-art svg { width: 100%; height: 100%; display:block; }
.hero-body { position: relative; padding: 30px 36px 0 36px; max-width: 640px; }
.hero .slashes { color:#E10600; font-size: 2rem; font-weight: 900; font-style: italic; letter-spacing: -4px; line-height: .8; }
.hero h1 { font-size: 3.4rem; font-weight: 900; font-style: italic; margin: 6px 0 0 0; line-height: .95; color:#fff; text-transform: uppercase; }
.hero h1 span { color: #E10600; }
.hero p { color: #D0D0DC; margin: 12px 0 0 0; font-size: 1.02rem; max-width: 470px; }
.chip { display:inline-block; padding: 4px 12px; margin: 14px 6px 0 0; border-radius: 999px; font-size: .76rem;
  background: rgba(255,255,255,.07); border: 1px solid rgba(255,255,255,.14); color:#fff; letter-spacing:.6px; text-transform: uppercase; }
.chip.red { background: #E10600; border-color: #E10600; font-weight: 700; }
.hero-stats { position: relative; display:grid; grid-template-columns: repeat(4, 1fr); gap: 12px; padding: 22px 24px 22px 24px; }
.hs { display:flex; align-items:center; gap: 14px; padding: 14px 18px; border-radius: 14px; background: rgba(12,12,18,.78);
  border: 1px solid #26263A; backdrop-filter: blur(6px); }
.hs b { display:block; font-size: 1.8rem; font-weight: 900; font-style: italic; line-height: 1; color:#fff; }
.hs small { color:#9A9AB0; letter-spacing: 1.2px; text-transform: uppercase; font-size:.72rem; }
.speedline { position:absolute; left:0; bottom:0; height:3px; width:100%;
  background: linear-gradient(90deg, transparent, #E10600, #FF8A3D, transparent); background-size: 200% 100%; animation: race 2.6s linear infinite; }
@keyframes race { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }

/* ---------- page header ---------- */
.phead { display:flex; align-items:center; gap: 14px; padding: 18px 24px; border-radius: 18px; margin-bottom: 14px;
  background: linear-gradient(100deg, #1A0204 0%, #2E0304 30%, #121219 75%); border: 1px solid rgba(225,6,0,.3); position: relative; overflow: hidden; }
.phead:after { content:""; position:absolute; right:-30px; top:0; bottom:0; width:220px; opacity:.13;
  background: conic-gradient(#fff 25%, #000 0 50%, #fff 0 75%, #000 0) 0 0/26px 26px; transform: skewX(-18deg); }
.phead .big { font-size: 2.2rem; }
.phead h2 { margin: 0; font-size: 2rem; font-weight: 900; font-style: italic; text-transform: uppercase; color: #fff; line-height: 1; }
.phead p { margin: 4px 0 0 0; color: #C8C8D6; font-size: .95rem; }

/* ---------- KPI cards ---------- */
.kpi { background: linear-gradient(160deg, #1A1A25 0%, #0F0F16 100%); border: 1px solid #26263A; border-radius: 16px;
  padding: 14px 16px 12px 18px; position: relative; overflow: hidden; min-height: 118px; height: 100%; container-type: inline-size; transition: transform .15s ease, border-color .15s ease; }
.kpi:hover { transform: translateY(-3px); border-color: rgba(225,6,0,.6); }
.kpi:before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background: var(--accent, #E10600); }
.kpi-top { display:flex; justify-content:space-between; align-items:flex-start; }
.kpi .lab { font-size: clamp(.62rem, 6.2cqi, .74rem); letter-spacing: 1.4px; text-transform: uppercase; color: #C9C9D6; font-weight: 600; }
.kpi .val { font-size: clamp(1.2rem, 14.5cqi, 2.15rem); font-weight: 900; font-style: italic; color: #fff; line-height: 1.1; }
.kpi .sub { font-size: .78rem; color: #9A9AB0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* ---------- tables ---------- */
table.pt { width: 100%; border-collapse: collapse; font-size: .92rem; }
table.pt th { text-align:left; font-weight:600; color:#8A8AA0; font-size:.72rem; letter-spacing:1.2px; text-transform:uppercase;
  padding: 8px 8px; border-bottom: 1px solid #26263A; }
table.pt td { padding: 9px 8px; border-bottom: 1px solid rgba(38,38,58,.6); color:#E8E8F0; }
table.pt tr:hover td { background: rgba(255,255,255,.03); }
table.pt td.pos { font-weight: 900; font-style: italic; font-size: 1.05rem; width: 38px; }
table.pt td.num { text-align: right; font-weight: 700; }
table.pt th.num { text-align: right; }
.tbar { display:inline-block; width:4px; height:18px; border-radius:2px; vertical-align: middle; margin-right: 10px; }
.muted { color: #9A9AB0 !important; }
.tyre { display:inline-flex; align-items:center; justify-content:center; width: 26px; height: 26px; border-radius: 50%;
  border: 3px solid var(--tc); color: var(--tc); font-weight: 900; font-size: .8rem; background: #0B0B10; }
.pitdot { display:inline-block; padding: 1px 7px; border-radius: 6px; background: rgba(39,244,210,.15); color: #27F4D2; font-size: .7rem; font-weight: 700; margin-left: 6px; }

/* ---------- calendar ---------- */
.cal { display:flex; gap: 12px; overflow-x: auto; padding: 6px 2px 10px 2px; scrollbar-width: thin; scrollbar-color: #E10600 #15151E; }
.cc { flex: 0 0 168px; border-radius: 16px; padding: 14px; background: linear-gradient(170deg,#1C1C27,#111118); border: 1px solid #26263A;
  transition: transform .15s ease, border-color .15s ease; }
.cc:hover { transform: translateY(-3px); border-color: rgba(225,6,0,.6); }
.cc.latest { border-color: #E10600; box-shadow: 0 0 0 1px #E10600, 0 10px 26px rgba(225,6,0,.25); }
.cc .r { color:#E10600; font-weight: 900; font-style: italic; font-size: .9rem; }
.cc .ct { color:#9A9AB0; font-size:.72rem; letter-spacing:1px; text-transform:uppercase; }
.cc .g { font-weight: 700; font-size: 1rem; color:#fff; line-height: 1.15; margin-top: 4px; min-height: 2.3em; }
.cc .d { color:#9A9AB0; font-size: .8rem; }
.cc svg { display:block; margin: 8px auto; }
.cc .st { display:block; text-align:center; padding: 4px 0; border-radius: 999px; font-size: .78rem; font-weight: 700;
  background: rgba(43,214,123,.14); color:#2BD67B; border: 1px solid rgba(43,214,123,.35); }
.cc .win { text-align:center; color:#FFD12E; font-size: .8rem; margin-top: 6px; font-weight: 600; }

/* ---------- driver profile ---------- */
.prof { position: relative; overflow: hidden; padding: 8px 4px 4px 4px; min-height: 330px; }
.prof .ghost { position:absolute; right: -6px; top: -26px; font-size: 13rem; font-weight: 900; font-style: italic; color: rgba(225,6,0,.18); line-height: 1; }
.prof .lab { color:#9A9AB0; font-size:.75rem; letter-spacing: 1.6px; text-transform: uppercase; position: relative; }
.prof .pname { position: relative; font-size: 4.2rem; font-weight: 900; font-style: italic; line-height: .95; color: #E10600; margin-top: 6px; }
.prof .pteam { position: relative; color:#E8E8F0; margin-top: 8px; font-size: 1rem; }
.prof .pstats { position: relative; display:flex; gap: 26px; margin-top: 42px; }
.prof .pstats div { border-right: 1px solid #26263A; padding-right: 26px; }
.prof .pstats div:last-child { border-right: 0; }
.prof .pstats b { display:block; font-size: 2.3rem; font-weight: 900; font-style: italic; color:#fff; line-height: 1; }
.prof .pstats small { color:#9A9AB0; letter-spacing: 1.2px; font-size: .72rem; }
.hl { display:grid; grid-template-columns: repeat(5, 1fr); gap: 0; border-radius: 14px; background: rgba(10,10,15,.6); border: 1px solid #26263A; margin-top: 6px; }
.hl > div { display:flex; align-items:center; gap: 12px; padding: 14px 16px; border-right: 1px solid #26263A; }
.hl > div:last-child { border-right: 0; }
.hl b { display:block; font-size: 1.5rem; font-weight: 900; font-style: italic; color:#fff; line-height: 1; }
.hl small { color:#9A9AB0; font-size: .7rem; letter-spacing: 1.1px; text-transform: uppercase; }

/* ---------- replay banner ---------- */
.replay { display:flex; align-items:center; gap: 22px; padding: 18px 24px; border-radius: 18px; margin: 4px 0 14px 0; flex-wrap: wrap;
  background: linear-gradient(100deg,#1A0204 0%,#2B0304 35%,#121219 80%); border: 1px solid rgba(225,6,0,.3); }
.replay .gp { font-size: 1.9rem; font-weight: 900; font-style: italic; text-transform: uppercase; color:#fff; line-height: 1; }
.replay .gp small { display:block; font-size: .85rem; font-style: normal; font-weight: 400; color:#C8C8D6; text-transform: none; margin-top: 4px; }
.lapbox { display:inline-flex; align-items:center; gap: 10px; padding: 8px 16px; border-radius: 12px; background: rgba(8,8,12,.7); border: 1px solid #3A1010; }
.lapbox b { font-size: 1.7rem; font-weight: 900; color: #FF3B30; font-style: italic; line-height: 1; }
.lapbox span { color:#C8C8D6; font-size: .85rem; letter-spacing: 1px; }
.condpill { padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: .82rem; letter-spacing: .8px; color: #0B0B10; }

/* ---------- insights ---------- */
.ins-top { display:flex; gap: 14px; align-items:center; padding: 16px 18px; border-radius: 14px; margin: 8px 0 10px 0;
  background: linear-gradient(120deg, rgba(255,209,46,.14), rgba(255,138,61,.06)); border: 1px solid rgba(255,209,46,.35); }
.ins-top div { font-size: 1.12rem; font-weight: 700; color:#fff; line-height: 1.25; }
.ins-top em { color: #FFD12E; font-style: normal; }
.ins-li { display:flex; gap: 12px; align-items:flex-start; padding: 8px 4px; color:#E0E0EA; font-size: .95rem; }
.card { background: linear-gradient(160deg,#1A1A25,#0F0F16); border: 1px solid #26263A; border-radius: 16px; padding: 16px 18px; height: 100%; }
.card.hot { background: linear-gradient(120deg, rgba(225,6,0,.22), #15151E 70%); border-color: rgba(225,6,0,.45); }
.card h4 { margin: 4px 0 6px 0; color: #fff; font-weight: 700; }
.card p { margin: 0; color: #CFCFDB; font-size: .92rem; }
.card .num { color: #E10600; font-weight: 900; font-style: italic; font-size: 1.7rem; line-height: 1; }
div[data-testid="stDataFrame"] { border: 1px solid #26263A; border-radius: 10px; }

/* ---------- motion layer ---------- */
.kpi .val { white-space: nowrap; font-variant-numeric: tabular-nums; }
@keyframes f1rise { from { opacity: 0; transform: translateY(18px); } to { opacity: 1; transform: none; } }
.kpi, .hs, .cc, .card, .phead, .replay { animation: f1rise .6s cubic-bezier(.2,.8,.2,1) both; }
div[data-testid="stColumn"]:nth-child(2) .kpi, div[data-testid="column"]:nth-child(2) .kpi { animation-delay: .06s; }
div[data-testid="stColumn"]:nth-child(3) .kpi, div[data-testid="column"]:nth-child(3) .kpi { animation-delay: .12s; }
div[data-testid="stColumn"]:nth-child(4) .kpi, div[data-testid="column"]:nth-child(4) .kpi { animation-delay: .18s; }
div[data-testid="stColumn"]:nth-child(5) .kpi, div[data-testid="column"]:nth-child(5) .kpi { animation-delay: .24s; }
div[data-testid="stColumn"]:nth-child(6) .kpi, div[data-testid="column"]:nth-child(6) .kpi { animation-delay: .30s; }
.hs:nth-child(2) { animation-delay: .08s; } .hs:nth-child(3) { animation-delay: .16s; } .hs:nth-child(4) { animation-delay: .24s; }
.kpi:after { content:""; position:absolute; top:0; left:-60%; width:40%; height:100%; pointer-events:none;
  background: linear-gradient(100deg, transparent, rgba(255,255,255,.07), transparent); transform: skewX(-20deg); transition: left .6s ease; }
.kpi:hover:after { left: 130%; }
.card { transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease; }
.card:hover { transform: translateY(-3px); border-color: rgba(225,6,0,.55); box-shadow: 0 12px 30px rgba(225,6,0,.15); }
.hero-stats { padding-bottom: 46px !important; }
.hero-car { position:absolute; bottom: 3px; left: 0; width: 132px; z-index: 2; pointer-events:none;
  animation: herocar 6.5s cubic-bezier(.55,.05,.35,1) infinite; filter: drop-shadow(0 0 10px rgba(225,6,0,.65)); }
.hero-car:before { content:""; position:absolute; right: 92%; bottom: 9px; width: 260px; height: 3px; border-radius: 2px;
  background: linear-gradient(90deg, transparent, rgba(225,6,0,.9)); }
.hero-car .wh { transform-box: fill-box; transform-origin: center; animation: spin .25s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes herocar { 0% { transform: translateX(-180px); } 55%, 100% { transform: translateX(calc(1560px + 40vw)); } }
.flagwave { display:inline-block; margin-left:auto; margin-right: 36px; position: relative; z-index: 1; flex: 0 0 auto; width: 120px; height: 56px; border-radius: 4px; transform-origin: left center;
  background: conic-gradient(#fff 25%, #000 0 50%, #fff 0 75%, #000 0) 0 0/14px 14px; animation: wave 1.6s ease-in-out infinite;
  -webkit-mask-image: linear-gradient(90deg, #000 60%, rgba(0,0,0,.65)); box-shadow: 0 6px 20px rgba(0,0,0,.5); }
@keyframes wave { 0%,100% { transform: perspective(300px) rotateY(0) skewY(0); } 50% { transform: perspective(300px) rotateY(-28deg) skewY(-4deg); } }
div[data-testid="stElementContainer"]:has(> iframe[height="0"]), div.element-container:has(> iframe[height="0"]),
div[data-testid="stElementContainer"]:has(iframe[title="st.iframe"][height="0"]) { display: none; }
@media (prefers-reduced-motion: reduce) { .kpi, .hs, .cc, .card, .phead, .replay, .hero-car, .flagwave { animation: none !important; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def inject_fx():
    """Intro (start lights + drift), synthesised sound and count-up numbers — see assets/f1fx.js.

    components.html renders inside a same-origin iframe, so the script below adds the effect layer to the
    main Streamlit page once per browser page load. Fails silently if the page cannot be reached.
    """
    fx = ROOT / "assets"
    try:
        js, css = (fx / "f1fx.js").read_text(encoding="utf-8"), (fx / "f1fx.css").read_text(encoding="utf-8")
    except OSError:
        return
    # 3D intro: Three.js (MIT, vendored in assets/vendor/three) + post-processing addons + the scene module.
    # If any file is missing the intro falls back to the 2D version.
    mods = {}
    try:
        vend = fx / "vendor" / "three" / "src"
        mods["three"] = (vend / "three.module.min.js").read_text(encoding="utf-8")
        for f in vend.glob("*.js"):
            if f.name != "three.module.min.js":
                mods[f.stem] = f.read_text(encoding="utf-8")
        mods["f1fx3d"] = (fx / "f1fx3d.js").read_text(encoding="utf-8")
    except OSError:
        mods = {}
    ver = hashlib.md5((js + css + "".join(mods.get(k, "") for k in sorted(mods))).encode()).hexdigest()[:10]
    # the large payload (~0.8 MB) is sent once per browser session; later reruns only send the version tag
    first = st.session_state.get("_f1fx_ver") != ver
    st.session_state["_f1fx_ver"] = ver
    data = {"js": js, "css": css, "ver": ver, "mods": mods} if first else {"ver": ver}
    payload = json.dumps(data).replace("</", "<\\/")
    components.html(f"""<script>
(function () {{
  try {{
    const P = window.parent, d = P.document, x = {payload};
    if (P.__f1fxVer === x.ver || !x.js) return;
    P.__f1fxVer = x.ver;
    P.__f1mods = x.mods; P.__f1mod3d = null;
    let st = d.getElementById("f1fx-css");
    if (!st) {{ st = d.createElement("style"); st.id = "f1fx-css"; d.head.appendChild(st); }}
    st.textContent = x.css;
    const s = d.createElement("script"); s.textContent = x.js; d.head.appendChild(s);
  }} catch (e) {{ console.warn("F1 fx layer unavailable", e); }}
}})();
</script>""", height=0)


inject_fx()

# --------------------------------------------------------------------------- #
# Small UI helpers
# --------------------------------------------------------------------------- #
ICONS = {
    "flag": '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
    "gauge": '<path d="M4 17a8 8 0 1 1 16 0"/><path d="M12 17l4-5"/>',
    "timer": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M9 2h6"/>',
    "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "trophy": '<path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0z"/><path d="M17 5h3v2a3 3 0 0 1-3 3M7 5H4v2a3 3 0 0 0 3 3"/>',
    "check": '<path d="M5 12l5 5 9-10"/>',
    "tyre": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
    "users": '<circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.5"/><path d="M15.5 14a5 5 0 0 1 5.5 6"/>',
    "helmet": '<path d="M3 16a9 9 0 0 1 18-2v4H3z"/><path d="M12 11h9"/>',
    "wrench": '<path d="M14.5 6.5a4 4 0 0 0 5 5L11 20a2.1 2.1 0 0 1-3-3z"/>',
    "bulb": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-4 10.5c.8.8 1 1.6 1 2.5h6c0-.9.2-1.7 1-2.5A6 6 0 0 0 12 3z"/>',
    "pin": '<path d="M12 21s-7-6-7-11a7 7 0 0 1 14 0c0 5-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "cal": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "spark": '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
    "up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "track": '<path d="M4 16c1-6 5-3 7-7s7-6 9 0-3 8-7 7-4 4-7 3-3-1-2-3z"/>',
}


def icon(name: str, size: int = 22, color: str = "currentColor", sw: float = 2) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


def html(s: str):
    st.markdown(s, unsafe_allow_html=True)


def style(fig: go.Figure, title: str = "", height: int = 380, legend: bool = True) -> go.Figure:
    fig.update_layout(
        title=dict(text=f"<b>{title.upper()}</b>" if title else "", x=0.01, font=dict(size=13, color=MUTED, family="Titillium Web")),
        height=height, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Titillium Web", color=TXT, size=12), margin=dict(l=8, r=8, t=36 if title else 12, b=8),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=11), orientation="h", y=-0.18),
        showlegend=legend, hoverlabel=dict(bgcolor="#1E1E2A", font_family="Titillium Web", bordercolor=RED))
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID)
    return fig


def show(fig):
    try:
        st.plotly_chart(fig, width="stretch", config=CHART_CFG)
    except TypeError:  # older Streamlit
        st.plotly_chart(fig, use_container_width=True, config=CHART_CFG)


def table(pdf: pd.DataFrame, **kw):
    try:
        st.dataframe(pdf, width="stretch", hide_index=True, **kw)
    except TypeError:
        st.dataframe(pdf, use_container_width=True, hide_index=True, **kw)


def panel():
    try:
        return st.container(border=True)
    except TypeError:
        return st.container()


def hdr(title: str, note: str = "", right: str = ""):
    html(f'<span class="pmark"></span><div class="ph"><div class="sec"><span class="sl">///</span>{title}</div>'
         f'<div class="ph-r">{right}</div></div>' + (f'<div class="note">{note}</div>' if note else ""))


def page_head(title: str, sub: str, extra: str = ""):
    html(f'<div class="phead"><div class="sl big">///</div><div><h2>{title}</h2><p>{sub}</p></div>{extra}</div>')


def kpi(col, label, value, sub="", accent=RED, ico="flag"):
    col.markdown(f'<div class="kpi" style="--accent:{accent}"><div class="kpi-top"><span class="lab">{label}</span>'
                 f'<span style="color:{accent}">{icon(ico, 26)}</span></div><div class="val">{value}</div>'
                 f'<div class="sub">{sub}</div></div>', unsafe_allow_html=True)


def team_color_map(teams) -> dict:
    return {t: TEAM_COLORS.get(t, "#888") for t in teams}


def tyre(c) -> str:
    if not isinstance(c, str) or not c or c == "UNKNOWN":
        return '<span class="tyre" style="--tc:#555">?</span>'
    return f'<span class="tyre" style="--tc:{COMPOUND_COLORS.get(c, "#888")}">{c[0]}</span>'


def dfmt(d, fmt="%b %d") -> str:
    try:
        return pd.to_datetime(d).strftime(fmt)
    except Exception:
        return "—"


def lapfmt(s) -> str:
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return "—"
    m = int(s // 60)
    return f"{m}:{s - 60 * m:06.3f}"


def replay_animation(pos: pd.DataFrame, sc_laps, order: list, maxlap: int, height: int = 610) -> go.Figure:
    """Broadcast-style lap chart that draws itself lap by lap (Plotly frames, ▶ Play / ❚❚ Pause)."""
    n_pos = int(pos.position.max())
    teams = pos.groupby("abbreviation").team.first()
    seen, styles = set(), {}
    for drv in order:
        t = teams.get(drv, "")
        styles[drv] = (TEAM_COLORS.get(t, "#888"), "dot" if t in seen else "solid", t)
        seen.add(t)
    series = {d: pos[pos.abbreviation == d].sort_values("lap") for d in order}

    def traces(L: int) -> list:
        out = []
        for d in order:
            g = series[d][series[d].lap <= L]
            col, dash, team = styles[d]
            txt = [""] * max(len(g) - 1, 0) + ([f"  {d}"] if len(g) else [])
            sizes = [0] * max(len(g) - 1, 0) + ([11] if len(g) else [])
            out.append(go.Scatter(x=g.lap.tolist(), y=g.position.tolist(), mode="lines+markers+text", name=d,
                                  text=txt, textposition="middle right", textfont=dict(size=10, color=col),
                                  line=dict(color=col, width=2.6, dash=dash, shape="spline", smoothing=.6),
                                  marker=dict(size=sizes, color=col, line=dict(color="#fff", width=1.5)),
                                  hovertemplate=f"<b>{d}</b> ({team})<br>lap %{{x}} · P%{{y}}<extra></extra>"))
        return out

    step = max(1, math.ceil(maxlap / 90))              # keep the animation light on very long races
    laps = list(range(1, maxlap + 1, step))
    if laps[-1] != maxlap:
        laps.append(maxlap)
    fig = go.Figure(data=traces(laps[0]),
                    frames=[go.Frame(data=traces(L), name=str(L),
                                     layout=go.Layout(title=dict(text=f"<b>LAP {L} / {maxlap}</b>"))) for L in laps])
    for lap in sc_laps:
        fig.add_vrect(x0=lap - .5, x1=lap + .5, fillcolor="#FFD12E", opacity=.10, line_width=0)
    fig = style(fig, f"LAP {laps[0]} / {maxlap}", height, legend=False)
    fig.update_layout(
        title=dict(font=dict(size=22, color="#FF3B30", family="Titillium Web"), x=.99, xanchor="right", y=.97),
        margin=dict(l=8, r=8, t=46, b=70),
        xaxis=dict(range=[0.5, maxlap + 4], title="lap"),
        yaxis=dict(range=[n_pos + .6, .4], dtick=1, title="position"),
        updatemenus=[dict(type="buttons", direction="left", x=0, y=1.13, xanchor="left", yanchor="top", pad=dict(r=6),
                          bgcolor="#E10600", bordercolor="#E10600", font=dict(color="#fff", size=13, family="Titillium Web"),
                          showactive=False, buttons=[
                              dict(label="▶  PLAY RACE", method="animate",
                                   args=[None, dict(frame=dict(duration=140, redraw=True), fromcurrent=True,
                                                    transition=dict(duration=0), mode="immediate")]),
                              dict(label="❚❚  PAUSE", method="animate",
                                   args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate",
                                                      transition=dict(duration=0))])])],
        sliders=[dict(active=0, x=0, y=-.02, len=1, yanchor="top", pad=dict(t=34, b=0),
                      bgcolor="#26263A", activebgcolor="#E10600", bordercolor="#26263A", tickcolor="#26263A",
                      font=dict(color=MUTED, size=10), currentvalue=dict(visible=False),
                      steps=[dict(method="animate", label=str(L),
                                  args=[[str(L)], dict(frame=dict(duration=0, redraw=True), mode="immediate",
                                                       transition=dict(duration=0))]) for L in laps])])
    return fig


HERO_CAR = ('<div class="hero-car"><svg viewBox="0 0 132 36" width="132" height="36" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M4 9h15v5H4z" fill="#E10600"/><path d="M9 14h3v8H9z" fill="#222"/>'
        '<path d="M6 27 L16 18 L40 17 L48 11 L60 11 L66 16 L82 15 L92 9 L100 9 L105 15 L124 21 L128 26 L128 29 L6 29 Z" fill="url(#hcg)"/>'
        '<path d="M28 23 H116" stroke="#fff" stroke-width="1.4" opacity=".85"/>'
        '<path d="M86 13 Q96 5 106 14" stroke="#111" stroke-width="2.4" fill="none"/><circle cx="95" cy="12" r="3.6" fill="#FFD12E"/>'
        '<path d="M112 29 H131 V31 H112 Z" fill="#E10600"/>'
        '<g class="wh"><circle cx="24" cy="28" r="7.5" fill="#0d0d10" stroke="#3a3a44" stroke-width="2"/><path d="M24 21v14M17 28h14" stroke="#55555f" stroke-width="1.2"/></g>'
        '<g class="wh"><circle cx="110" cy="28.5" r="6.5" fill="#0d0d10" stroke="#3a3a44" stroke-width="2"/><path d="M110 22v13M103.5 28.5h13" stroke="#55555f" stroke-width="1.2"/></g>'
        '<defs><linearGradient id="hcg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff3b2a"/><stop offset="1" stop-color="#9e0400"/></linearGradient></defs>'
        '</svg></div>')


def hero_art(year: str) -> str:
    rng = np.random.default_rng(7)
    lights = "".join(
        f'<circle cx="{600 + 330 * math.cos(a):.1f}" cy="{215 - 150 * math.sin(a):.1f}" r="{1.4 + 1.8 * math.sin(a):.1f}" '
        f'fill="#fff" opacity="{.25 + .7 * math.sin(a):.2f}"/>' for a in np.linspace(0.12, math.pi - 0.12, 38))
    lights2 = "".join(
        f'<circle cx="{600 + 260 * math.cos(a):.1f}" cy="{222 - 110 * math.sin(a):.1f}" r="1.3" fill="#B9A6FF" '
        f'opacity="{.2 + .5 * math.sin(a):.2f}"/>' for a in np.linspace(0.15, math.pi - 0.15, 30))
    streaks = "".join(
        f'<line x1="{x:.0f}" y1="{y:.0f}" x2="{x + ln:.0f}" y2="{y - ln * .08:.0f}" stroke="url(#stk)" stroke-width="{w:.1f}"/>'
        for x, y, ln, w in zip(rng.uniform(80, 700, 16), rng.uniform(150, 310, 16), rng.uniform(80, 240, 16), rng.uniform(1, 3, 16)))
    return (
        '<svg viewBox="0 0 900 330" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">'
        '<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#170406"/>'
        '<stop offset=".6" stop-color="#0D0D14"/><stop offset="1" stop-color="#08080C"/></linearGradient>'
        '<linearGradient id="road" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#1B1B24"/><stop offset="1" stop-color="#0E0E14"/></linearGradient>'
        '<linearGradient id="stk" x1="0" x2="1"><stop offset="0" stop-color="#E10600" stop-opacity="0"/>'
        '<stop offset=".7" stop-color="#FF3B30" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        '<radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#E10600" stop-opacity=".75"/>'
        '<stop offset="1" stop-color="#E10600" stop-opacity="0"/></radialGradient>'
        '<filter id="bl"><feGaussianBlur stdDeviation="5"/></filter></defs>'
        '<rect width="900" height="330" fill="url(#sky)"/>'
        '<ellipse cx="620" cy="215" rx="380" ry="90" fill="url(#glow)" opacity=".55"/>'
        f'<g filter="url(#bl)" opacity=".6">{lights}</g>{lights}{lights2}'
        f'<text x="890" y="300" text-anchor="end" font-size="190" font-weight="900" font-style="italic" '
        f'font-family="Titillium Web" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="2">{year}</text>'
        '<polygon points="180,330 900,330 900,292 705,206 675,206" fill="url(#road)"/>'
        '<line x1="180" y1="330" x2="675" y2="206" stroke="#E10600" stroke-width="7" stroke-dasharray="16 12"/>'
        '<line x1="180" y1="330" x2="675" y2="206" stroke="#fff" stroke-width="7" stroke-dasharray="16 12" stroke-dashoffset="16" opacity=".85"/>'
        '<line x1="560" y1="330" x2="690" y2="206" stroke="rgba(255,255,255,.18)" stroke-width="2" stroke-dasharray="18 16"/>'
        f'<g opacity=".9">{streaks}</g>'
        '<ellipse cx="610" cy="262" rx="70" ry="14" fill="#E10600" filter="url(#bl)" opacity=".8"/>'
        '<rect x="596" y="252" width="28" height="7" rx="2" fill="#FF3B30"/>'
        '</svg>')


# --------------------------------------------------------------------------- #
# Spark session & base data (cached once per server)
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner="🔧 Firing up Spark and loading the cleaned lap table…")
def spark_data():
    spark = get_spark("F1-Dashboard", shuffle_partitions=4)
    df = load_clean(spark).cache()
    df.count()  # materialise the cache
    return spark, df


class Filters(NamedTuple):
    seasons: tuple
    events: tuple
    groups: tuple
    teams: tuple
    compounds: tuple
    circuit_type: str
    clean_only: bool


def filt(df: DataFrame, f: Filters, *, group=True, team=True, compound=True, clean=True) -> DataFrame:
    c = F.col("season").isin(list(f.seasons))
    if f.events:
        c &= F.col("event").isin(list(f.events))
    if group and f.groups:
        c &= F.col("session_group").isin(list(f.groups))
    if team and f.teams:
        c &= F.col("team").isin(list(f.teams))
    if compound and f.compounds:
        c &= F.col("compound").isin(list(f.compounds))
    if f.circuit_type != "All":
        c &= F.col("circuit_type") == f.circuit_type
    out = df.filter(c)
    if clean and f.clean_only:
        out = out.filter("is_clean_lap")
    return out


def med(col: str):
    return F.expr(f"percentile_approx({col}, 0.5, 1000)")


@st.cache_data(show_spinner=False)
def options():
    _, df = spark_data()
    ev = (df.groupBy("season", "event", "grand_prix", "round").count().orderBy("season", "round").toPandas())
    teams = sorted(r[0] for r in df.select("team").distinct().collect())
    return ev, teams


# ------------------------------- aggregations ------------------------------ #
@st.cache_data(show_spinner=False)
def agg_kpis(f: Filters) -> dict:
    _, df = spark_data()
    base = filt(df, f, clean=False)
    r = base.agg(
        F.count("*").alias("laps"),
        F.avg(F.col("is_clean_lap").cast("int")).alias("clean_ratio"),
        F.expr("percentile_approx(CASE WHEN is_clean_lap THEN pace_gap_pct END, 0.5, 1000)").alias("pace_gap"),
        F.max("speed_st").alias("top_speed"),
        F.countDistinct("season", "event").alias("events"),
        F.countDistinct("abbreviation").alias("drivers"),
        F.countDistinct(F.when(F.col("team") != "Reserve / Rookie", F.col("team"))).alias("teams"),
        F.avg(F.when(F.col("session_group").isin(*COMPETITIVE),
                     (F.col("deletion_type") == "Track limits").cast("int"))).alias("tl_rate"),
        med("pit_lane_s").alias("pit"),
        F.avg(F.when(F.col("session_group") == "Race",
                     F.col("track_condition").isin("Safety Car", "VSC", "Red Flag").cast("int"))).alias("neutral"),
    ).collect()[0].asDict()
    return r


@st.cache_data(show_spinner=False)
def agg_team_pace(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, clean=False).filter("is_clean_lap AND team != 'Reserve / Rookie'")
    return (d.groupBy("team").agg(med("pace_gap_pct").alias("median_pace_gap_pct"), F.count("*").alias("clean_laps"),
                                  F.round(F.avg("speed_st_w"), 1).alias("avg_trap_kph"),
                                  F.round(100 * F.stddev("pace_gap_pct") / F.avg("pace_gap_pct"), 1).alias("variability"))
             .orderBy("median_pace_gap_pct").toPandas())


@st.cache_data(show_spinner=False)
def agg_quali_trend(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    q = filt(df, f, group=False, team=False, compound=False, clean=False).filter(
        (F.col("session_type") == "qualifying") & ~F.col("deleted") & F.col("lap_time_s").isNotNull()
        & (F.col("team") != "Reserve / Rookie"))
    tb = q.groupBy("season", "round", "grand_prix", "session_date", "team").agg(F.min("lap_time_s").alias("best"))
    w = W.partitionBy("season", "round")
    tb = (tb.withColumn("gap_to_pole_pct", F.round((F.col("best") / F.min("best").over(w) - 1) * 100, 3))
            .withColumn("rolling3", F.round(F.avg("gap_to_pole_pct").over(
                W.partitionBy("season", "team").orderBy("round").rowsBetween(-2, 0)), 3)))
    if f.teams:
        tb = tb.filter(F.col("team").isin(list(f.teams)))
    return tb.orderBy("session_date").toPandas()


@st.cache_data(show_spinner=False)
def agg_conditions(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    return filt(df, f, clean=False).groupBy("track_condition").count().toPandas()


@st.cache_data(show_spinner=False)
def agg_driver_rank(f: Filters, limit: int | None = 22) -> pd.DataFrame:
    _, df = spark_data()
    q = filt(df, f, group=False, team=False, compound=False, clean=False).filter(
        (F.col("session_type") == "qualifying") & ~F.col("deleted") & F.col("lap_time_s").isNotNull())
    best = q.groupBy("season", "round", "abbreviation", "team").agg(F.min("lap_time_s").alias("best"))
    ranked = best.withColumn("rk", F.dense_rank().over(W.partitionBy("season", "round").orderBy("best")))
    if f.teams:
        ranked = ranked.filter(F.col("team").isin(list(f.teams)))
    out = (ranked.groupBy("abbreviation").agg(
                F.first("team").alias("team"), F.round(F.avg("rk"), 2).alias("avg_rank"),
                F.sum((F.col("rk") == 1).cast("int")).alias("poles"), F.sum((F.col("rk") <= 3).cast("int")).alias("top3"),
                F.count("*").alias("sessions"))
           .filter("sessions >= 3").orderBy("avg_rank"))
    if limit:
        out = out.limit(limit)
    return out.toPandas()


@st.cache_data(show_spinner=False)
def agg_h2h(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    q = filt(df, f, group=False, compound=False, clean=False).filter(
        (F.col("session_type") == "qualifying") & ~F.col("deleted") & F.col("lap_time_s").isNotNull()
        & (F.col("team") != "Reserve / Rookie"))
    best = q.groupBy("season", "round", "team", "abbreviation").agg(F.min("lap_time_s").alias("best"))
    w = W.partitionBy("season", "round", "team")
    h = (best.withColumn("n", F.count("*").over(w)).filter("n = 2")
             .withColumn("mate", F.sum("best").over(w) - F.col("best"))
             .withColumn("won", (F.col("best") < F.col("mate")).cast("int"))
             .withColumn("gap", 100 * (F.col("best") / F.col("mate") - 1)))
    return (h.groupBy("team", "abbreviation").agg(F.sum("won").alias("wins"), F.count("*").alias("sessions"),
                                                  F.round(med("gap"), 3).alias("median_gap_pct"))
             .withColumn("win_pct", F.round(100 * F.col("wins") / F.col("sessions"), 1))
             .orderBy("team", F.desc("win_pct")).toPandas())


@st.cache_data(show_spinner=False)
def agg_compounds(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, clean=False).filter(F.col("compound") != "UNKNOWN")
    return d.groupBy("season", "compound").agg(F.count("*").alias("laps")).orderBy("season").toPandas()


@st.cache_data(show_spinner=False)
def agg_degradation(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, clean=False).filter(
        "is_clean_lap AND session_group = 'Race' AND stint_lap <= 40")
    d = d.filter(F.col("compound").isin(*DRY_COMPOUNDS))
    w = W.partitionBy("session_key", "driver_number", "stint").orderBy("lap")
    d = (d.withColumn("prev_lap", F.lag("lap").over(w)).withColumn("prev_t", F.lag("lap_time_s").over(w))
          .filter(F.col("prev_lap") == F.col("lap") - 1).withColumn("delta", F.col("lap_time_s") - F.col("prev_t")))
    w2 = W.partitionBy("compound").orderBy("stint_lap").rowsBetween(W.unboundedPreceding, 0)
    return (d.groupBy("compound", "stint_lap").agg(F.avg("delta").alias("avg_delta"), F.count("*").alias("n"))
             .filter("n >= 25").withColumn("cum_loss_s", F.sum("avg_delta").over(w2))
             .orderBy("compound", "stint_lap").toPandas())


@st.cache_data(show_spinner=False)
def agg_pits(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, compound=False, clean=False).filter(
        F.col("pit_lane_s").isNotNull() & (F.col("team") != "Reserve / Rookie"))
    return (d.groupBy("team").agg(med("pit_lane_s").alias("median_s"),
                                  F.expr("percentile_approx(pit_lane_s, 0.25, 1000)").alias("p25"),
                                  F.expr("percentile_approx(pit_lane_s, 0.75, 1000)").alias("p75"),
                                  F.count("*").alias("stops"))
             .orderBy("median_s").toPandas())


@st.cache_data(show_spinner=False)
def agg_segments(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    seg = (F.when(F.col("track_condition").isin("Safety Car", "VSC", "Red Flag", "Yellow"), "Neutralised")
            .when(F.col("is_pit_lap"), "Pit")
            .when(F.col("lap_time_s").isNull() | F.col("is_pace_outlier"), "Invalid/Outlier")
            .when(F.col("pace_gap_pct") <= 3, "Push (≤3%)").when(F.col("pace_gap_pct") <= 7, "Managed (3–7%)")
            .otherwise("Off-pace (>7%)"))
    d = filt(df, f, group=False, clean=False).filter("session_group = 'Race'").withColumn("segment", seg)
    return d.groupBy("circuit_type", "segment").count().toPandas()


@st.cache_data(show_spinner=False)
def race_sessions(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter(
        F.col("session_group").isin("Race", "Sprint"))
    return (d.groupBy("session_key", "season", "round", "grand_prix", "session_name").count()
             .orderBy(F.desc("season"), F.desc("round"), "session_name").toPandas())


@st.cache_data(show_spinner=False)
def race_story(session_key: str) -> pd.DataFrame:
    _, df = spark_data()
    return (df.filter(F.col("session_key") == session_key)
              .select("lap", "abbreviation", "team", "position", "lap_time_s", "compound", "track_condition",
                      "is_pit_in_lap", "stint", "pace_gap_pct")
              .orderBy("lap").toPandas())


@st.cache_data(show_spinner=False)
def agg_momentum(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    r = filt(df, f, group=False, team=False, compound=False, clean=False).filter(
        (F.col("session_group") == "Race") & F.col("position").isNotNull() & (F.col("team") != "Reserve / Rookie"))
    w_all = W.partitionBy("season", "round", "abbreviation").orderBy("lap").rowsBetween(W.unboundedPreceding, W.unboundedFollowing)
    per = (r.withColumn("p1", F.first("position").over(w_all)).withColumn("pf", F.last("position").over(w_all))
             .groupBy("season", "round", "grand_prix", "abbreviation", "team")
             .agg(F.first("p1").alias("p1"), F.first("pf").alias("pf"))
             .withColumn("gained", F.col("p1") - F.col("pf")))
    w_cum = W.partitionBy("season", "abbreviation").orderBy("round").rowsBetween(W.unboundedPreceding, 0)
    per = per.withColumn("cumulative", F.sum("gained").over(w_cum))
    if f.teams:
        per = per.filter(F.col("team").isin(list(f.teams)))
    return per.orderBy("season", "round").toPandas()


@st.cache_data(show_spinner=False)
def agg_circuits(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter("event_kind = 'Grand Prix'")
    return (d.groupBy("circuit", "country", "circuit_type").agg(
                F.round(F.avg(F.when(F.col("session_group") == "Race", F.col("speed_st_w"))), 1).alias("avg_trap_kph"),
                F.max("speed_st").alias("max_trap_kph"),
                F.round(100 * F.avg(F.when(F.col("session_group") == "Race",
                                           F.col("track_condition").isin("Safety Car", "VSC", "Red Flag").cast("int"))), 2).alias("neutralised_pct"),
                F.round(1000 * F.avg(F.when(F.col("session_group").isin(*COMPETITIVE),
                                            (F.col("deletion_type") == "Track limits").cast("int"))), 1).alias("track_limits_per_1k"),
                F.round(med("pit_lane_s"), 2).alias("median_pit_s"),
                F.round(F.avg(F.when(F.col("is_clean_lap") & (F.col("session_group") == "Race"), F.col("s1_share"))), 4).alias("s1_share"),
                F.count("*").alias("laps"))
             .orderBy(F.desc("avg_trap_kph")).toPandas())


# ---- new aggregations for the redesigned views ---- #
@st.cache_data(show_spinner=False)
def agg_calendar(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter("event_kind = 'Grand Prix'")
    return (d.groupBy("season", "round", "event", "grand_prix", "country", "circuit", "circuit_type")
             .agg(F.max("session_date").alias("date"), F.countDistinct("session_key").alias("sessions"))
             .orderBy("season", "round").toPandas())


@st.cache_data(show_spinner=False)
def agg_winners(f: Filters) -> pd.DataFrame:
    """Race winner = classified P1 on the last completed lap (window row_number)."""
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter(
        (F.col("session_group") == "Race") & F.col("position").isNotNull())
    w = W.partitionBy("season", "round").orderBy(F.desc("lap"), F.asc("position"))
    return (d.withColumn("rn", F.row_number().over(w)).filter("rn = 1")
             .select("season", "round", "abbreviation", "team").toPandas())


@st.cache_data(show_spinner=False)
def agg_driver_stats(f: Filters) -> pd.DataFrame:
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter(F.col("team") != "Reserve / Rookie")
    rc = "is_clean_lap AND session_group = 'Race'"
    return (d.groupBy("abbreviation").agg(
                F.expr("max_by(team, session_date)").alias("team"),
                F.expr("max_by(driver_number, session_date)").alias("driver_number"),
                F.expr(f"percentile_approx(CASE WHEN {rc} THEN pace_gap_pct END, 0.5, 1000)").alias("race_pace"),
                F.expr(f"stddev(CASE WHEN {rc} THEN pace_gap_pct END)").alias("race_sd"),
                F.expr(f"sum(CASE WHEN {rc} THEN 1 ELSE 0 END)").alias("race_laps"),
                (1000 * F.avg(F.when(F.col("session_group").isin(*COMPETITIVE),
                                     (F.col("deletion_type") == "Track limits").cast("int")))).alias("tl_per_1k"),
                F.max("speed_st").alias("top_speed"))
             .filter("race_laps >= 20").toPandas())


@st.cache_data(show_spinner=False)
def driver_profiles(f: Filters) -> pd.DataFrame:
    """Percentile-based 60–99 ratings, compared against the whole field (team filter ignored)."""
    fa = f._replace(teams=())
    p = agg_driver_stats(fa)
    if p.empty:
        return p
    q = agg_driver_rank(fa, limit=None)[["abbreviation", "avg_rank", "poles", "top3", "sessions"]]
    h = agg_h2h(fa).groupby("abbreviation").agg(h2h_wins=("wins", "sum"), h2h_sessions=("sessions", "sum")).reset_index()
    h["h2h_pct"] = 100 * h.h2h_wins / h.h2h_sessions
    m = agg_momentum(fa).groupby("abbreviation").agg(gained_total=("gained", "sum"), gained_avg=("gained", "mean"),
                                                      races=("gained", "size")).reset_index()
    w = agg_winners(fa).groupby("abbreviation").size().rename("wins").reset_index()
    p = (p.merge(q, on="abbreviation", how="left").merge(h, on="abbreviation", how="left")
          .merge(m, on="abbreviation", how="left").merge(w, on="abbreviation", how="left"))
    for c in ["wins", "poles", "top3", "h2h_wins", "h2h_sessions", "gained_total"]:
        p[c] = p[c].fillna(0).astype(int)

    def score(s, higher_better=True):
        return (60 + 39 * s.rank(pct=True, ascending=higher_better)).round(0).fillna(60)

    p["s_quali"] = score(p.avg_rank, False)
    p["s_pace"] = score(p.race_pace, False)
    p["s_cons"] = score(p.race_sd, False)
    p["s_craft"] = score(p.gained_avg, True)
    p["s_h2h"] = score(p.h2h_pct, True)
    p["s_disc"] = score(p.tl_per_1k, False)
    p["overall"] = p[["s_quali", "s_pace", "s_cons", "s_craft", "s_h2h", "s_disc"]].mean(axis=1).round(0)
    return p.sort_values("overall", ascending=False).reset_index(drop=True)


# Bonus clustering: the dashboard shows the K-Means results produced by the notebook (Bonus section), which saves
#   outputs/clusters.csv          one row per driver × Grand Prix weekend with its cluster and name
#   outputs/cluster_profiles.csv  one row per cluster: size, average features, name, business use
#   outputs/cluster_k.csv         silhouette score for every K tried
CLUSTER_FILES = [OUTPUT_DIR / "clusters.csv", OUTPUT_DIR / "cluster_profiles.csv", OUTPUT_DIR / "cluster_k.csv"]


@st.cache_data(show_spinner=False)
def load_clusters(stamp: tuple):   # stamp = file modification times, so re-running the notebook refreshes the page
    if not all(p.exists() for p in CLUSTER_FILES[:2]):
        return None, None, None
    assign, prof = pd.read_csv(CLUSTER_FILES[0]), pd.read_csv(CLUSTER_FILES[1])
    ks = pd.read_csv(CLUSTER_FILES[2]) if CLUSTER_FILES[2].exists() else None
    prof["share_pct"] = (100 * prof["size"] / prof["size"].sum()).round(1)
    return assign, prof, ks


def cluster_stamp() -> tuple:
    return tuple(p.stat().st_mtime if p.exists() else 0 for p in CLUSTER_FILES)


# --------------------------------------------------------------------------- #
# Decision advisor — role-based recommendations, computed live from the filtered data
# --------------------------------------------------------------------------- #
ROLES = {
    "💼 Investor / Team owner": "Putting money into a team: which team to back, which is improving, which is a risk.",
    "🏁 Team Principal": "Where does my team lose the most time, and what to fix first.",
    "🧠 Race Strategist": "Tyre, pit-stop and safety-car calls for the next races.",
    "🔍 Driver scout": "Which drivers to sign, which are undervalued, which need coaching.",
    "🏟️ Race promoter / Circuit owner": "Which circuit changes improve safety, racing and the show.",
}


@st.cache_data(show_spinner=False)
def agg_team_ops(f: Filters) -> pd.DataFrame:
    """Per team: median clean race-lap pace gap, typical lap time, track-limit deletions per 1,000 competitive laps."""
    _, df = spark_data()
    d = filt(df, f, group=False, team=False, compound=False, clean=False).filter(F.col("team") != "Reserve / Rookie")
    rc = "is_clean_lap AND session_group = 'Race'"
    return (d.groupBy("team").agg(
                F.expr(f"percentile_approx(CASE WHEN {rc} THEN pace_gap_pct END, 0.5, 1000)").alias("race_pace"),
                F.expr(f"percentile_approx(CASE WHEN {rc} THEN lap_time_s END, 0.5, 1000)").alias("lap_s"),
                (1000 * F.avg(F.when(F.col("session_group").isin(*COMPETITIVE),
                                     (F.col("deletion_type") == "Track limits").cast("int")))).alias("tl_per_1k"),
                F.expr(f"sum(CASE WHEN {rc} THEN 1 ELSE 0 END)").alias("race_laps"))
             .filter("race_laps >= 50").toPandas())


def _team_trend(qt: pd.DataFrame) -> pd.DataFrame:
    """Qualifying gap to pole: first half vs second half of the season (positive change = improving)."""
    rows = []
    for team, g in qt.groupby("team"):
        rounds = sorted(g["round"].unique())
        if len(rounds) < 4:
            continue
        mid = rounds[len(rounds) // 2]
        early, late = g[g["round"] < mid].gap_to_pole_pct.mean(), g[g["round"] >= mid].gap_to_pole_pct.mean()
        rows.append((team, early, late, early - late))
    return pd.DataFrame(rows, columns=["team", "early", "late", "improve"])


def _deg_rates(deg: pd.DataFrame) -> dict:
    """Net lap-time change per lap between stint laps 10 and 25 (slope of the cumulative curve)."""
    out = {}
    for comp, g in deg.groupby("compound"):
        g = g[(g.stint_lap >= 10) & (g.stint_lap <= 25)]
        if len(g) >= 6:
            out[comp] = float(np.polyfit(g.stint_lap, g.cum_loss_s, 1)[0])
    return out


def _decision(tag: str, title: str, body: str, why: str, where: str, tone: str = "go"):
    col = {"go": "#2BD67B", "watch": "#FFD12E", "risk": "#FF5A4E", "info": "#6692FF"}[tone]
    html(f'<div class="adv" style="--c:{col}"><div class="adv-tag">{tag}</div><h4>{title}</h4><p>{body}</p>'
         f'<div class="adv-why"><b>Evidence:</b> {why}</div><div class="adv-where">📍 {where}</div></div>')


def _rng(s: pd.Series, d: int = 1, unit: str = "") -> str:
    lo, hi = float(s.min()), float(s.max())
    return f"{lo:.{d}f}{unit}" if round(lo, d) == round(hi, d) else f"{lo:.{d}f}–{hi:.{d}f}{unit}"


def _top(pdf: pd.DataFrame, col: str, asc: bool, n: int = 3) -> pd.DataFrame:
    return pdf.dropna(subset=[col]).sort_values(col, ascending=asc).head(n)


def advise(role: str, f: Filters):
    season = max(f.seasons)
    cur = f._replace(seasons=(season,), events=(), teams=(), compounds=(), groups=("Race",), clean_only=False)
    span = f._replace(events=(), teams=(), compounds=(), groups=("Race",), clean_only=False)
    span_txt = f"{min(f.seasons)}–{max(f.seasons)}" if len(f.seasons) > 1 else str(season)

    if role.startswith("💼"):
        ops, pits, wins = agg_team_ops(cur), agg_pits(cur), agg_winners(cur)
        tr = _team_trend(agg_quali_trend(cur))
        if ops.empty:
            st.info("Not enough race data in the selected season."); return
        ops = ops.merge(pits[["team", "median_s"]], on="team", how="left").merge(tr, on="team", how="left")
        ops["wins"] = ops.team.map(wins.groupby("team").size()).fillna(0).astype(int)
        ops = ops.sort_values("race_pace")
        best = ops.iloc[0]
        _decision("LOW RISK · BACK THE BENCHMARK", f"{best.team}",
                  f"Fastest race pace of {season}: median clean lap only {best.race_pace:.2f}% off the session best, "
                  f"with {best.wins} race win{'s' if best.wins != 1 else ''}. The safest place for capital that needs results now.",
                  f"median race-pace gap, rank 1 of {len(ops)} teams; wins = P1 on the final lap.", "Teams · Overview", "go")
        grow = ops[(ops.team != best.team) & ops.improve.notna()].sort_values("improve", ascending=False)
        if not grow.empty and grow.iloc[0].improve > 0:
            g = grow.iloc[0]
            _decision("GROWTH · BUY THE MOMENTUM", f"{g.team}",
                      f"Closed the qualifying gap to pole from {g.early:.2f}% (first half of {season}) to {g.late:.2f}% (second half), "
                      f"the biggest improvement in the field. Development is working: entry price is lower than the benchmark's, upside is higher.",
                      "average qualifying gap to pole, first vs second half of the season.", "Teams · qualifying trend", "go")
        worst = ops.iloc[-1]
        worsening = tr.set_index("team").improve.get(worst.team, np.nan)
        trend_txt = (f"and it got worse during the season ({worsening:+.2f} pts)" if pd.notna(worsening) and worsening < 0
                     else "even though it improved a little during the season" if pd.notna(worsening) else "")
        _decision("HIGH RISK · ONLY WITH A TURNAROUND PLAN", f"{worst.team}",
                  f"Slowest race pace ({worst.race_pace:.2f}% off the best) {trend_txt}. Invest only with conditions: technical "
                  f"leadership changes and milestones tied to closing the gap.",
                  f"median race-pace gap, rank {len(ops)} of {len(ops)}.", "Teams", "risk")
        ops["ops_score"] = ops.median_s.rank() + ops.tl_per_1k.rank()
        oo = ops.dropna(subset=["ops_score"]).sort_values("ops_score")
        o = oo.iloc[0] if not oo.empty else None
        if o is not None:
            _decision("MANAGEMENT QUALITY SIGNAL", f"{o.team}",
                      f"Best-run operation: median pit-lane time {o.median_s:.1f} s and {o.tl_per_1k:.1f} track-limit deletions per 1,000 laps. "
                      f"Execution that consistent usually reflects good management, a sound base for a long-term stake.",
                      "combined rank of pit-lane time and track-limit rate.", "Strategy & Tyres · Teams", "info")
        st.caption("Sporting-performance signals from lap data only: not financial advice.")

    elif role.startswith("🏁"):
        ops, pits, h2h = agg_team_ops(cur), agg_pits(cur), agg_h2h(cur)
        teams_ = ops.sort_values("race_pace").team.tolist()
        if not teams_:
            st.info("Not enough race data in the selected season."); return
        pre = f.teams[0] if f.teams and f.teams[0] in teams_ else teams_[len(teams_) // 2]
        team = st.selectbox("Your team", teams_, index=teams_.index(pre), key="adv_team")
        t = ops.set_index("team").loc[team]
        best = ops.sort_values("race_pace").iloc[0]
        lap = t.lap_s if pd.notna(t.lap_s) else 90.0
        pace_s = max(0.0, (t.race_pace - best.race_pace) / 100 * lap)
        pit_t = pits.set_index("team").median_s.get(team, np.nan)
        pit_best = pits.median_s.min()
        pit_loss = max(0.0, (pit_t - pit_best) * 1.5) if pd.notna(pit_t) else 0.0
        tl_med = ops.tl_per_1k.median()
        items = []
        if pace_s > 0.05:
            items.append((pace_s * 55, "go",
                          ("PRIORITY · CAR PERFORMANCE", f"Find {pace_s:.2f} s per lap of race pace",
                           f"{team} runs {t.race_pace:.2f}% off the session best on clean race laps vs {best.race_pace:.2f}% for {best.team}: "
                           f"about {pace_s:.2f} s/lap, or ~{pace_s * 55:.0f} s over a 55-lap race. Put the development budget into race-pace upgrades and tyre management first.",
                           f"median clean race-lap gap, {season}; typical lap {lap:.0f} s.", "Teams · Drivers")))
        if pit_loss > 0.3:
            items.append((pit_loss, "go",
                          ("QUICK WIN · PIT STOPS", f"Cut {pit_t - pit_best:.1f} s from every stop",
                           f"Median pit-lane time {pit_t:.1f} s vs {pit_best:.1f} s for the best crew: ~{pit_loss:.1f} s per race at 1.5 stops. "
                           f"Pit-crew training and equipment are cheaper than aero upgrades for the same gain.",
                           "median pit-entry → pit-exit time per team.", "Strategy & Tyres · Pit-lane efficiency")))
        if pd.notna(t.tl_per_1k) and t.tl_per_1k > tl_med * 1.2:
            items.append((5.0, "watch",
                          ("DISCIPLINE · TRACK LIMITS", f"Bring track limits down from {t.tl_per_1k:.1f} to ≤ {tl_med:.1f} per 1,000 laps",
                           f"{team} loses laps to track-limit deletions at {t.tl_per_1k / tl_med:.1f}× the field median. Deleted laps cost qualifying positions "
                           f"and repeated offences bring 5-s penalties: add simulator work on the worst corners.",
                           "track-limit deletions per 1,000 qualifying, sprint and race laps.", "Circuits · Teams")))
        th = h2h[h2h.team == team].sort_values("win_pct", ascending=False)
        if len(th) >= 2 and th.iloc[0].win_pct >= 70:
            a, b = th.iloc[0], th.iloc[-1]
            items.append((4.0, "watch",
                          ("DRIVER LINE-UP", f"Second seat: support or replace {b.abbreviation}",
                           f"{a.abbreviation} out-qualifies {b.abbreviation} in {a.win_pct:.0f}% of sessions. A team scores with both cars: give "
                           f"{b.abbreviation} engineering focus now, and review the seat for next season if the gap stays.",
                           "teammate qualifying head-to-head.", "Drivers · Teammate battles")))
        if not items:
            _decision("HOLD COURSE", f"{team} is at or near the front on every metric",
                      "No metric is clearly behind the best team: protect the current organisation and keep development spending on race pace.",
                      "race pace, pit-lane time, track limits and teammate balance vs the field.", "Teams", "info")
        for _, tone, args in sorted(items, key=lambda x: -x[0]):
            _decision(*args, tone=tone)
        if items:
            st.caption("Ordered by estimated time lost per race: fix the top card first.")

    elif role.startswith("🧠"):
        deg = _deg_rates(agg_degradation(span))
        pit_med = agg_kpis(span)["pit"] or 22.0
        if {"SOFT", "HARD"} <= deg.keys():
            extra = deg["SOFT"] - deg["HARD"]
            cost20 = max(0.0, extra) * 20
            ok = cost20 < pit_med
            _decision("TYRES · OPENING STINT", "Start on SOFT" if ok else "Start on MEDIUM / HARD",
                      f"Between stint laps 10 and 25 the soft loses {extra:+.3f} s/lap vs the hard. Over a 20-lap stint that is "
                      f"~{cost20:.1f} s, {'less' if ok else 'more'} than one pit stop ({pit_med:.1f} s). "
                      + ("The soft's early grip pays for itself: use it for track position at the start." if ok
                         else "The extra stop or the time lost outweighs the soft's grip: go long on a harder tyre."),
                      f"lag-based degradation on consecutive clean race laps, {span_txt}.", "Strategy & Tyres · Degradation", "go")
        circ = agg_circuits(span)
        circ = circ[circ.laps >= 2000]
        if not circ.empty:
            hi = _top(circ, "neutralised_pct", False)
            lo = _top(circ, "neutralised_pct", True, 2)
            _decision("SAFETY CAR · FLEXIBLE PLAN", ", ".join(hi.circuit),
                      f"{_rng(hi.neutralised_pct, 1, '%')} of race laps run behind SC/VSC/red flag here. "
                      f"Keep a pit window open and avoid stopping just before likely incidents: a stop under SC costs about half the time.",
                      "share of race laps neutralised per circuit.", "Circuits", "watch")
            _decision("COMMIT EARLY", ", ".join(lo.circuit),
                      f"Only {_rng(lo.neutralised_pct, 1, '%')} neutralised laps: a safety car is unlikely. "
                      f"Commit to the optimal stop lap or undercut, don't wait for luck.",
                      "share of race laps neutralised per circuit.", "Circuits", "info")
            cheap, dear = _top(circ, "median_pit_s", True, 2), _top(circ, "median_pit_s", False, 2)
            _decision("STOP COUNT", f"2-stop at {', '.join(cheap.circuit)} · 1-stop at {', '.join(dear.circuit)}",
                      f"A stop costs {_rng(cheap.median_pit_s, 1, ' s')} at the first pair but "
                      f"{_rng(dear.median_pit_s, 1, ' s')} at the second. Cheap pit lanes reward an extra stop "
                      f"on fresh tyres; expensive ones reward going long.",
                      "median pit-lane time per circuit.", "Circuits · Strategy & Tyres", "go")

    elif role.startswith("🔍"):
        p = driver_profiles(cur)
        if p.empty:
            st.info("Not enough race data in the selected season."); return
        team_rank = agg_team_ops(cur).sort_values("race_pace").team.tolist()
        front = set(team_rank[:3])
        a = p.iloc[0]
        _decision("READY NOW", f"{a.abbreviation} ({a.team})",
                  f"Best overall rating in {season}: {a.overall:.0f}/99 (quali {a.s_quali:.0f}, race pace {a.s_pace:.0f}, consistency {a.s_cons:.0f}). "
                  f"Top target if the seat and budget are available.", "driver ratings, percentile vs the whole field.", "Drivers", "go")
        hid = p[~p.team.isin(front) & (p.h2h_sessions >= 6)].sort_values(["h2h_pct", "overall"], ascending=False).head(1)
        if not hid.empty:
            h = hid.iloc[0]
            _decision("UNDERVALUED", f"{h.abbreviation} ({h.team})",
                      f"Beats the teammate in {h.h2h_pct:.0f}% of qualifying sessions in a car outside the top 3. The teammate is the only "
                      f"fair benchmark, so this driver is probably better than the results show.",
                      "teammate qualifying head-to-head; top 3 teams by race pace excluded.", "Drivers · Teammate battles", "go")
        rc = p[(p.races >= 5) & (p.s_pace >= 70) & (p.abbreviation != a.abbreviation)].sort_values("gained_avg", ascending=False).head(1)
        if not rc.empty:
            r = rc.iloc[0]
            _decision("RACE-DAY SPECIALIST", f"{r.abbreviation} ({r.team})",
                      f"{r.gained_avg:+.1f} places per race with a race-pace score of {r.s_pace:.0f}: strong on Sundays even when qualifying "
                      f"goes wrong. Good fit for a team with a weak one-lap car.", "places gained + race-pace percentile.", "Drivers", "info")
        dis = p.sort_values("s_disc").head(1)
        if not dis.empty:
            d = dis.iloc[0]
            _decision("NEEDS COACHING", f"{d.abbreviation} ({d.team})",
                      f"Lowest discipline score ({d.tl_per_1k:.1f} track-limit deletions per 1,000 laps). Track limits are a technique "
                      f"issue that simulator work can fix: sign only with a coaching plan.", "track-limit deletions per 1,000 laps.", "Drivers", "watch")

    else:  # promoter / circuit owner
        circ = agg_circuits(span)
        circ = circ[circ.laps >= 2000]
        if circ.empty:
            st.info("Not enough circuit data in the selection."); return
        tl = _top(circ, "track_limits_per_1k", False)
        _decision("TRACK DESIGN", f"Fix corner exits at {', '.join(tl.circuit)}",
                  f"{_rng(tl.track_limits_per_1k)} track-limit deletions per 1,000 laps. Gravel "
                  f"strips or higher kerbs at the worst exits stop deleted laps, which confuse fans and change results after the flag.",
                  f"track-limit deletions per 1,000 competitive laps, {span_txt}.", "Circuits", "go")
        sc = _top(circ, "neutralised_pct", False)
        _decision("SAFETY INVESTMENT", f"Faster recovery at {', '.join(sc.circuit)}",
                  f"{_rng(sc.neutralised_pct, 1, '%')} of race laps are neutralised. More recovery cranes "
                  f"and marshal posts and wider run-off shorten safety-car periods, so fans get more green-flag racing.",
                  "share of race laps under SC / VSC / red flag.", "Circuits", "watch")
        pl = _top(circ, "median_pit_s", False, 2)
        _decision("PIT LANE", f"Review pit entry/exit at {', '.join(pl.circuit)}",
                  f"A stop costs {_rng(pl.median_pit_s, 1, ' s')} here vs {circ.median_pit_s.median():.1f} s at a typical circuit. Teams avoid "
                  f"stopping, so races become one-stop processions: a shorter pit lane brings strategy variety back.",
                  "median pit-lane time per circuit.", "Circuits", "info")
        fast = _top(circ, "max_trap_kph", False, 1).iloc[0]
        _decision("MARKETING", f"Sell the speed at {fast.circuit}",
                  f"Highest speed-trap reading in the selection: {fast.max_trap_kph:.0f} km/h. Use it in ticket and TV marketing.",
                  "maximum speed-trap reading per circuit.", "Circuits", "info")


if hasattr(st, "dialog"):
    @st.dialog("🎯 Decision advisor", width="large")
    def advisor_dialog(f: Filters):
        html("""<style>
.adv { border:1px solid #26263A; border-left:4px solid var(--c); border-radius:12px; padding:12px 16px; margin:10px 0;
       background:linear-gradient(160deg,#1A1A25,#0F0F16); }
.adv-tag { font-size:.7rem; letter-spacing:1.4px; font-weight:700; color:var(--c); }
.adv h4 { margin:2px 0 6px 0; color:#fff; font-weight:800; font-style:italic; }
.adv p { margin:0 0 6px 0; color:#DADAE6; font-size:.93rem; }
.adv-why { color:#9A9AB0; font-size:.8rem; } .adv-where { color:#9A9AB0; font-size:.78rem; margin-top:2px; }
</style>""")
        role = st.radio("Who are you?", list(ROLES), key="adv_role", horizontal=True)
        st.caption(ROLES[role] + f" Based on the sidebar's season selection ({', '.join(map(str, f.seasons)) if len(f.seasons) <= 3 else f'{min(f.seasons)}–{max(f.seasons)}'}); "
                   "season-level advice uses the latest season selected.")
        with st.spinner("Reading the data for this role…"):
            advise(role, f)


# --------------------------------------------------------------------------- #
# Sidebar — navigation + global filters
# --------------------------------------------------------------------------- #
spark_data()
ev, all_teams = options()
seasons_all = sorted(ev.season.unique().tolist())

PAGES = ["🏠  Overview", "👤  Drivers", "🏎️  Teams", "🛞  Strategy & Tyres", "📈  Race Replay",
         "🗺️  Circuits", "🧬  Driver DNA", "💡  Insights"]

with st.sidebar:
    html('<div class="brand"><div class="mark"><i></i><i></i><i></i></div>'
         '<div><div class="bt">PIT <span>WALL</span></div><div class="bs">Analyze. Predict. Win.</div></div></div>')
    try:
        adv_click = st.button("🎯  Decision advisor", type="primary", width="stretch", help="Pick your role and get data-driven decisions")
    except TypeError:
        adv_click = st.button("🎯  Decision advisor", type="primary", use_container_width=True)
    page = st.radio("Navigation", PAGES, label_visibility="collapsed")
    html('<div class="side-h">Global filters</div>')
    seasons = st.multiselect("Season", seasons_all, default=[max(seasons_all)])
    if not seasons:
        seasons = seasons_all
    ev_sel = ev[ev.season.isin(seasons)].drop_duplicates("event").sort_values(["round"])
    ev_labels = dict(zip(ev_sel.event, ev_sel.grand_prix.str.replace(" Grand Prix", " GP")))
    events = st.multiselect("Grand Prix", list(ev_labels), format_func=lambda e: ev_labels.get(e, e),
                            placeholder="All Grands Prix")
    groups = st.multiselect("Session", ["Race", "Qualifying", "Sprint", "Practice", "Testing"],
                            default=["Race"], help="Applies to KPIs and lap-level charts. Qualifying-specific charts always use qualifying.")
    teams = st.multiselect("Team", [t for t in all_teams if t != "Reserve / Rookie"], placeholder="All teams")
    compounds = st.multiselect("Tyre compound", list(COMPOUND_COLORS), placeholder="All compounds")
    circuit_type = st.selectbox("Circuit type", ["All", "Permanent", "Street"])
    clean_only = st.toggle("Clean laps only", value=False,
                           help="Green flag, no pit, not deleted, not an outlier (pace charts always use clean laps)")

f = Filters(tuple(sorted(seasons)), tuple(sorted(events)), tuple(sorted(groups)), tuple(sorted(teams)),
            tuple(sorted(compounds)), circuit_type, clean_only)

if adv_click and hasattr(st, "dialog"):
    advisor_dialog(f)

k = agg_kpis(f)
cal = agg_calendar(f)
winners = agg_winners(f)
if not cal.empty:
    cal = cal.merge(winners.rename(columns={"abbreviation": "winner", "team": "winner_team"}),
                    on=["season", "round"], how="left")
latest = cal.iloc[-1] if not cal.empty else None
season_txt = ", ".join(map(str, f.seasons)) if len(f.seasons) <= 3 else f"{min(f.seasons)}–{max(f.seasons)}"

with st.sidebar:
    if latest is not None:
        wtxt = f"🏆 {latest.winner}" if isinstance(latest.get("winner"), str) else "Classification pending"
        html(f'<div class="side-card"><span style="color:#FFD12E">{icon("trophy", 30)}</span><div>'
             f'<div class="t">Latest Grand Prix</div><div class="g">{latest.grand_prix.replace(" Grand Prix", " GP")}</div>'
             f'<div class="w">{wtxt} · {dfmt(latest.date)}</div></div></div>')
    st.caption("Data: FastF1 lap timing 2018-2026 · Aggregated with PySpark · Big Data Analytics project")

# --------------------------------------------------------------------------- #
# Top bar
# --------------------------------------------------------------------------- #
gp_txt = latest.grand_prix if latest is not None else "No Grand Prix in selection"
data_through = dfmt(cal.date.max(), "%d %b %Y") if not cal.empty else "—"
html(f'<div class="topbar"><span class="pill-live"><i></i>LATEST</span><span class="tb-gp">{gp_txt}</span>'
     f'<span class="tb-sp"></span><span class="tb-chip">{icon("cal", 16)} Season {season_txt}</span>'
     f'<span class="tb-chip">{icon("clock", 16)} Data through {data_through}</span></div>')

if not k["laps"]:
    st.warning("No laps match the current filters — widen the selection in the sidebar.")
    st.stop()

fmt = lambda v, s="", d=1: "—" if v is None else f"{v:,.{d}f}{s}"  # noqa: E731

# =========================================================================== #
# 1. OVERVIEW
# =========================================================================== #
if page == PAGES[0]:
    chips = (f'<span class="chip red">🗓 {season_txt}</span><span class="chip">⏱ {", ".join(f.groups) or "All sessions"}</span>'
             f'<span class="chip">🛞 {", ".join(f.compounds) or "All compounds"}</span>'
             f'<span class="chip">📍 {f.circuit_type} circuits</span>')
    stats = [("flag", k["events"] or 0, "Events"), ("helmet", k["drivers"] or 0, "Drivers"),
             ("users", k["teams"] or 0, "Teams"), ("timer", f'{k["laps"]:,}', "Laps analysed")]
    stat_html = "".join(f'<div class="hs"><span style="color:{RED}">{icon(i, 30)}</span><div><b>{v}</b><small>{lab}</small></div></div>'
                        for i, v, lab in stats)
    html(f'<div class="hero"><div class="hero-art">{hero_art(str(max(f.seasons)))}</div>'
         f'<div class="hero-body"><div class="slashes">///</div><h1>F1 Lap<br><span>Intelligence</span></h1>'
         f'<p>Every timed lap, every session — pace, tyres, strategy and race craft decoded with PySpark.</p>{chips}</div>'
         f'<div class="hero-stats">{stat_html}</div><div class="speedline"></div>' + HERO_CAR + '</div>')

    c = st.columns(6)
    kpi(c[0], "Laps analysed", f"{k['laps']:,}", "after cleaning & filters", RED, "flag")
    kpi(c[1], "Clean-lap ratio", fmt(100 * (k['clean_ratio'] or 0), "%"), "green · no pit · valid", "#2BD67B", "check")
    kpi(c[2], "Median pace gap", fmt(k['pace_gap'], "%", 2), "clean lap vs session best", "#FF8A3D", "timer")
    kpi(c[3], "Top speed", fmt(k['top_speed'], "", 0), "km/h · max speed trap", "#27F4D2", "gauge")
    kpi(c[4], "Track limits", fmt(1000 * k['tl_rate'] if k['tl_rate'] is not None else None, "", 1),
        "deleted laps / 1,000 (Q·S·R)", "#FFD12E", "bolt")
    kpi(c[5], "Pit-lane time", fmt(k['pit'], " s", 2), f"median · {fmt(100 * (k['neutral'] or 0), '% neutralised')}", "#6692FF", "wrench")
    st.write("")

    l, r = st.columns([1.25, 1])
    with l:
        with panel():
            hdr("Driver standings", "Race wins, qualifying poles and average qualifying rank in the selection.")
            dr = agg_driver_rank(f, limit=None)
            wc = winners.groupby("abbreviation").size().rename("wins").reset_index()
            if f.teams:
                wc = wc[wc.abbreviation.isin(dr.abbreviation)]
            sd = dr.merge(wc, on="abbreviation", how="outer")
            sd["wins"] = sd.wins.fillna(0).astype(int)
            sd["poles"] = sd.poles.fillna(0).astype(int)
            sd = sd.dropna(subset=["team"]).sort_values(["wins", "poles", "avg_rank"], ascending=[False, False, True]).head(8)
            if sd.empty:
                st.info("No qualifying / race data for this selection.")
            else:
                rows = "".join(
                    f'<tr><td class="pos">{i}</td><td><span class="tbar" style="background:{TEAM_COLORS.get(row.team, "#888")}"></span>'
                    f'<b>{row.abbreviation}</b></td><td class="muted">{row.team}</td><td class="num">{row.wins}</td>'
                    f'<td class="num">{row.poles}</td><td class="num">{"—" if pd.isna(row.avg_rank) else f"{row.avg_rank:.2f}"}</td></tr>'
                    for i, row in enumerate(sd.itertuples(), 1))
                html(f'<table class="pt"><tr><th>Pos</th><th>Driver</th><th>Team</th><th class="num">Wins</th>'
                     f'<th class="num">Poles</th><th class="num">Avg Q</th></tr>{rows}</table>')
    with r:
        with panel():
            hdr("Wins by team", "Race winners in the selection (classified P1 on the final lap).")
            wt = winners.groupby("team").size().rename("wins").reset_index().sort_values("wins", ascending=False)
            if wt.empty:
                st.info("No races in this selection.")
            else:
                fig = go.Figure(go.Pie(labels=wt.team, values=wt.wins, hole=.64, sort=False,
                                       marker=dict(colors=[TEAM_COLORS.get(t, "#888") for t in wt.team], line=dict(color=BG, width=3)),
                                       textinfo="value", textfont=dict(size=14, color="#fff"),
                                       hovertemplate="%{label}: %{value} wins<extra></extra>"))
                fig.add_annotation(text=f"<b>{int(wt.wins.sum())}</b><br><span style='font-size:11px;color:{MUTED}'>RACES</span>",
                                   showarrow=False, font=dict(size=26, color="#fff"))
                fig = style(fig, "", 330)
                fig.update_layout(legend=dict(orientation="v", y=.5, x=1.02, yanchor="middle"))
                show(fig)

    l, r = st.columns([1.6, 1])
    with l:
        with panel():
            hdr("Season momentum", "Cumulative places gained (position after lap 1 → final), race by race — top 6.")
            mo = agg_momentum(f)
            if mo.empty:
                st.info("No race data for this selection.")
            else:
                mo["key"] = mo.abbreviation + " " + mo.season.astype(str)
                keep = mo.groupby("key").gained.sum().sort_values(ascending=False).head(6).index
                mm = mo[mo.key.isin(keep)]
                fig = px.line(mm, x="round", y="cumulative", color="key", markers=True,
                              color_discrete_sequence=["#3A6FF7", "#FF8000", RED, "#27F4D2", "#FFD12E", "#C77DFF"],
                              hover_data={"grand_prix": True, "gained": True})
                fig.update_traces(line=dict(width=2.6), marker=dict(size=6))
                fig.add_hline(y=0, line_color=MUTED, line_dash="dot")
                fig.update_xaxes(title="round"); fig.update_yaxes(title="cumulative places gained")
                fig = style(fig, "", 360)
                fig.update_layout(legend=dict(orientation="h", y=1.08, x=1, xanchor="right"))
                show(fig)
    with r:
        with panel():
            hdr("Track conditions", "Share of laps by flag state.")
            cd = agg_conditions(f)
            fig = px.pie(cd, names="track_condition", values="count", hole=.64, color="track_condition",
                         color_discrete_map=COND_COLORS)
            fig.update_traces(textinfo="percent", textfont_size=12, marker=dict(line=dict(color=BG, width=3)))
            g = 100 * (cd.loc[cd.track_condition == "Green", "count"].sum() / max(cd["count"].sum(), 1))
            fig.add_annotation(text=f"<b>{g:.0f}%</b><br><span style='font-size:11px;color:{MUTED}'>GREEN</span>",
                               showarrow=False, font=dict(size=24, color="#fff"))
            show(style(fig, "", 360))

    with panel():
        hdr("Race calendar", "Grands Prix in the selection · winner from the final classified lap.",
            right=f"{len(cal)} events")
        if cal.empty:
            st.info("No Grands Prix in this selection.")
        else:
            cards = []
            for i, row in enumerate(cal.itertuples()):
                is_latest = i == len(cal) - 1
                win = f'<div class="win">🏆 {row.winner}</div>' if isinstance(row.winner, str) else '<div class="win">&nbsp;</div>'
                track = (f'<svg width="96" height="54" viewBox="0 0 24 24" fill="none" stroke="{RED}" stroke-width="1.6" '
                         f'stroke-linecap="round" stroke-linejoin="round"><g transform="rotate({(int(row.round) * 47) % 360} 12 12)">'
                         f'{ICONS["track"]}</g></svg>')
                season_tag = f" · {row.season}" if len(f.seasons) > 1 else ""
                cards.append(
                    f'<div class="cc{" latest" if is_latest else ""}"><div class="r">R{int(row.round)}<span class="ct"> · {row.country}{season_tag}</span></div>'
                    f'<div class="g">{row.grand_prix.replace(" Grand Prix", " GP")}</div><div class="d">{dfmt(row.date)} · {row.circuit_type}</div>'
                    f'{track}<span class="st">{"Latest" if is_latest else "Completed"}</span>{win}</div>')
            html(f'<div class="cal">{"".join(cards)}</div>')

# =========================================================================== #
# 2. DRIVERS
# =========================================================================== #
elif page == PAGES[1]:
    page_head("Drivers", "Profiles, qualifying hierarchy and teammate battles — ratings are percentiles vs the whole field.")
    prof_df = driver_profiles(f)
    if f.teams and not prof_df.empty:
        prof_df = prof_df[prof_df.team.isin(f.teams)]
    with panel():
        if prof_df.empty:
            hdr("Driver profile")
            st.info("Not enough race laps for a driver profile in this selection.")
        else:
            top = st.columns([1, 3])
            drv = top[0].selectbox("Driver", prof_df.abbreviation.tolist(), index=0)
            hdr("Driver profile", right="ratings 60–99 · percentile vs field")
            p = prof_df[prof_df.abbreviation == drv].iloc[0]
            tc = TEAM_COLORS.get(p.team, "#888")
            try:
                num = str(int(float(p.driver_number)))
            except (TypeError, ValueError):
                num = ""
            l, r = st.columns([1, 1.15])
            with l:
                html(f'<div class="prof"><div class="ghost">{num}</div><div class="lab">Driver profile</div>'
                     f'<div class="pname">{p.abbreviation}</div>'
                     f'<div class="pteam"><span class="tbar" style="background:{tc}"></span>{p.team}</div>'
                     f'<div class="pstats"><div><b>{int(p.overall)}</b><small>RATING</small></div>'
                     f'<div><b>{int(p.wins)}</b><small>WINS</small></div><div><b>{int(p.poles)}</b><small>POLES</small></div></div></div>')
            with r:
                cats = ["Qualifying", "Race pace", "Consistency", "Racecraft", "Teammate H2H", "Discipline"]
                vals = [p.s_quali, p.s_pace, p.s_cons, p.s_craft, p.s_h2h, p.s_disc]
                theta = [f"{c.upper()}<br><b>{v:.0f}</b>" for c, v in zip(cats, vals)]
                fig = go.Figure()
                fig.add_trace(go.Scatterpolar(r=[79.5] * 7, theta=theta + [theta[0]], mode="lines", name="Field median",
                                              line=dict(color=MUTED, width=1.5, dash="dot"), hoverinfo="skip"))
                fig.add_trace(go.Scatterpolar(r=vals + [vals[0]], theta=theta + [theta[0]], fill="toself", name=drv,
                                              fillcolor="rgba(225,6,0,.28)", line=dict(color=RED, width=2.6),
                                              marker=dict(size=7, color=RED), hovertemplate="%{r:.0f}<extra></extra>"))
                fig.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)",
                                             radialaxis=dict(range=[40, 100], showticklabels=False, gridcolor=GRID, linecolor=GRID),
                                             angularaxis=dict(gridcolor=GRID, linecolor=GRID, tickfont=dict(size=11, color=TXT))))
                show(style(fig, "", 360, legend=False))
            h2h_txt = f"{p.h2h_wins}–{p.h2h_sessions - p.h2h_wins}" if p.h2h_sessions else "—"
            items = [("trophy", "—" if pd.isna(p.avg_rank) else f"{p.avg_rank:.1f}", "Avg quali rank"),
                     ("flag", int(p.top3), "Top-3 quali"),
                     ("users", h2h_txt, "Teammate H2H"),
                     ("up", f"{p.gained_total:+d}", "Places gained"),
                     ("timer", "—" if pd.isna(p.race_pace) else f"{p.race_pace:.2f}%", "Race pace gap")]
            html('<div class="hl">' + "".join(
                f'<div><span style="color:{RED}">{icon(i, 28)}</span><div><b>{v}</b><small>{lab}</small></div></div>'
                for i, v, lab in items) + "</div>")

    l, r = st.columns([1, 1])
    with l:
        with panel():
            hdr("Qualifying hierarchy", "Driver rank inside every qualifying session (dense_rank), averaged. Label = poles.")
            dr = agg_driver_rank(f)
            if not dr.empty:
                fig = px.bar(dr, x="avg_rank", y="abbreviation", orientation="h", color="team",
                             color_discrete_map=team_color_map(dr.team),
                             text=dr.poles.map(lambda x: f"🏆 {x}" if x else ""),
                             hover_data={"poles": True, "top3": True, "sessions": True})
                fig.update_yaxes(categoryorder="total descending", title=None)
                fig.update_xaxes(title="average qualifying rank (lower = better)")
                fig.update_traces(textposition="outside", marker_line_width=0)
                show(style(fig, "", 600, legend=False))
    with r:
        with panel():
            hdr("Teammate head-to-head", "Qualifying — same car, different driver: the cleanest measure of driver contribution.")
            h = agg_h2h(f)
            if not h.empty:
                fig = px.bar(h, x="win_pct", y="abbreviation", color="team", orientation="h",
                             color_discrete_map=team_color_map(h.team),
                             text=h.apply(lambda x: f"{int(x.wins)}–{int(x.sessions - x.wins)}", axis=1),
                             hover_data={"median_gap_pct": True})
                fig.add_vline(x=50, line_dash="dot", line_color=MUTED)
                fig.update_yaxes(categoryorder="array", categoryarray=h.sort_values(["team", "win_pct"]).abbreviation.tolist(), title=None)
                fig.update_xaxes(range=[0, 105], title="% of sessions ahead of teammate")
                fig.update_traces(marker_line_width=0)
                show(style(fig, "", 600, legend=False))

# =========================================================================== #
# 3. TEAMS
# =========================================================================== #
elif page == PAGES[2]:
    page_head("Teams", "Race pace, car character and the development race in qualifying.")
    tp = agg_team_pace(f)
    l, r = st.columns([1.3, 1])
    with l:
        with panel():
            hdr("Team pace comparison", "Median clean-lap gap to the session's fastest lap — lower is faster.")
            if tp.empty:
                st.info("No clean laps for this selection.")
            else:
                fig = px.bar(tp, x="median_pace_gap_pct", y="team", orientation="h", color="team",
                             color_discrete_map=team_color_map(tp.team), text=tp.median_pace_gap_pct.round(2),
                             hover_data={"clean_laps": ":,", "avg_trap_kph": True, "team": False})
                fig.update_traces(textposition="outside", marker_line_width=0)
                fig.update_yaxes(categoryorder="total descending", title=None)
                fig.update_xaxes(title="median pace gap (%)")
                show(style(fig, "", 440, legend=False))
    with r:
        with panel():
            hdr("Car character", "Straight-line speed (winsorised trap) vs race pace; bubble = clean laps.")
            if not tp.empty:
                fig = px.scatter(tp, x="avg_trap_kph", y="median_pace_gap_pct", size="clean_laps", color="team",
                                 color_discrete_map=team_color_map(tp.team), text="team", size_max=46)
                fig.update_traces(textposition="top center", textfont=dict(size=10), marker=dict(line=dict(width=1, color="#000")))
                fig.update_yaxes(autorange="reversed", title="median pace gap (%) ↑ faster")
                fig.update_xaxes(title="avg speed trap (km/h)")
                show(style(fig, "", 440, legend=False))

    with panel():
        hdr("Qualifying gap to pole — development race", "Every qualifying session; line = rolling 3-round average (window function).")
        qt = agg_quali_trend(f)
        if not qt.empty:
            mode = st.radio("Show", ["Rolling 3-round avg", "Raw per round"], horizontal=True, label_visibility="collapsed")
            ycol = "rolling3" if mode.startswith("Rolling") else "gap_to_pole_pct"
            qt["label"] = qt.season.astype(str) + " · R" + qt["round"].astype(str) + " " + qt.grand_prix.str.replace(" Grand Prix", "")
            fig = px.line(qt, x="session_date", y=ycol, color="team", color_discrete_map=team_color_map(qt.team),
                          markers=True, hover_data={"label": True, "gap_to_pole_pct": ":.3f", "session_date": False})
            fig.update_traces(line=dict(width=2.6), marker=dict(size=6))
            fig.update_yaxes(title="gap to pole (%)", rangemode="tozero")
            fig.update_xaxes(title=None)
            show(style(fig, "", 440))

# =========================================================================== #
# 4. STRATEGY & TYRES
# =========================================================================== #
elif page == PAGES[3]:
    page_head("Strategy & Tyres", "Compound choices, degradation, pit-lane efficiency and how race laps are spent.")
    l, r = st.columns([1, 1.25])
    with l:
        with panel():
            hdr("Compound usage", "Share of laps by tyre per season.")
            cu = agg_compounds(f)
            if not cu.empty:
                cu["share"] = 100 * cu.laps / cu.groupby("season").laps.transform("sum")
                fig = px.bar(cu, x="season", y="share", color="compound", color_discrete_map=COMPOUND_COLORS,
                             category_orders={"compound": ["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"]},
                             text=cu.share.round(0).astype(int).astype(str) + "%")
                fig.update_traces(marker_line_color="#000", marker_line_width=1, textfont_color="#000")
                fig.update_xaxes(type="category", title=None); fig.update_yaxes(title="% of laps")
                show(style(fig, "", 420))
    with r:
        with panel():
            hdr("Tyre degradation curve", "Lag-based lap-to-lap change on consecutive clean race laps (net of fuel burn).")
            dg = agg_degradation(f)
            if not dg.empty:
                fig = px.line(dg, x="stint_lap", y="cum_loss_s", color="compound",
                              color_discrete_map={**COMPOUND_COLORS, "HARD": "#DADADA"},
                              hover_data={"avg_delta": ":.3f", "n": True})
                fig.update_traces(line=dict(width=3.5))
                fig.add_hline(y=0, line_color=MUTED, line_dash="dot")
                fig.update_xaxes(title="tyre age (laps into stint)"); fig.update_yaxes(title="cumulative lap-time change (s)")
                show(style(fig, "", 420))

    l, r = st.columns([1.25, 1])
    with l:
        with panel():
            hdr("Pit-lane efficiency", "Median pit-entry → pit-exit time per team. Whiskers = inter-quartile range.")
            pt = agg_pits(f)
            if not pt.empty:
                fig = go.Figure(go.Bar(x=pt.team, y=pt.median_s, marker_color=[TEAM_COLORS.get(t, "#888") for t in pt.team],
                                       error_y=dict(type="data", symmetric=False, array=pt.p75 - pt.median_s,
                                                    arrayminus=pt.median_s - pt.p25, color=MUTED),
                                       text=pt.median_s.round(2), textposition="outside",
                                       hovertemplate="%{x}<br>median %{y:.2f}s<extra></extra>"))
                fig.update_yaxes(title="seconds", range=[pt.p25.min() - 1.5, pt.p75.max() + 1.2])
                show(style(fig, "", 400, legend=False))
    with r:
        with panel():
            hdr("Race-lap segmentation", "Multi-condition classification of every race lap.")
            sg = agg_segments(f)
            if not sg.empty:
                sg["pct"] = 100 * sg["count"] / sg.groupby("circuit_type")["count"].transform("sum")
                fig = px.bar(sg, x="circuit_type", y="pct", color="segment", color_discrete_map=SEG_COLORS,
                             category_orders={"segment": list(SEG_COLORS)}, text=sg.pct.round(1))
                fig.update_traces(textposition="inside", textfont_size=10)
                fig.update_xaxes(title=None); fig.update_yaxes(title="% of race laps")
                show(style(fig, "", 400))

# =========================================================================== #
# 5. RACE REPLAY
# =========================================================================== #
elif page == PAGES[4]:
    rs = race_sessions(f)
    if rs.empty:
        page_head("Race Replay", "Scrub through any race lap by lap.")
        st.info("No race sessions for this selection.")
    else:
        rs["label"] = rs.season.astype(str) + " · R" + rs["round"].astype(str) + " · " + rs.grand_prix + " — " + rs.session_name
        c1, c2 = st.columns([1.3, 2])
        pick = c1.selectbox("Choose a race", rs.label.tolist(), index=0)
        sk = rs.loc[rs.label == pick, "session_key"].iloc[0]
        meta = rs.loc[rs.label == pick].iloc[0]
        story = race_story(sk)
        story["is_pit_in_lap"] = story.is_pit_in_lap.fillna(False).astype(bool)
        pos = story.dropna(subset=["position"])
        if pos.empty:
            st.info("No position data for this race.")
        else:
            maxlap = int(pos.lap.max())
            L = c2.slider("Replay lap", 1, maxlap, maxlap) if maxlap > 1 else 1
            sc = (story.groupby("lap").track_condition.agg(lambda s: s.isin(["Safety Car", "VSC", "Red Flag"]).mean()) > .5)
            at = pos[pos.lap == L].sort_values("position")
            cm = story[story.lap == L].track_condition.mode()
            cond = cm.iloc[0] if len(cm) else "Green"

            html(f'<div class="replay"><span class="pill-live"><i></i>REPLAY</span>'
                 f'<div class="gp">{meta.grand_prix}<small>{meta.season} · Round {int(meta["round"])} · {meta.session_name}</small></div>'
                 f'<span class="tb-sp"></span><span class="lapbox">{icon("timer", 24, "#FF3B30")}<b>LAP {L} / {maxlap}</b></span>'
                 f'<span class="condpill" style="background:{COND_COLORS.get(cond, "#888")}">{str(cond).upper()}</span></div>')

            P = story[story.lap <= L].pivot_table(index="lap", columns="abbreviation", values="lap_time_s", aggfunc="first")
            leader = at.abbreviation.iloc[0] if not at.empty else None

            def gap_txt(drv):
                if drv == leader:
                    return "—"
                if leader not in P.columns or drv not in P.columns:
                    return "·"
                diff = (P[drv] - P[leader]).dropna()
                return f"+{diff.sum():.1f}s" if len(diff) else "·"

            l, r = st.columns([1, 1.7])
            with l:
                with panel():
                    hdr("Standings", f"Order at the end of lap {L} · gap ≈ summed lap-time difference to the leader.")
                    rows = "".join(
                        f'<tr><td class="pos">{int(row.position)}</td><td><span class="tbar" style="background:{TEAM_COLORS.get(row.team, "#888")}"></span>'
                        f'<b>{row.abbreviation}</b>{"<span class=pitdot>PIT</span>" if row.is_pit_in_lap else ""}</td>'
                        f'<td class="num">{gap_txt(row.abbreviation)}</td><td style="text-align:center">{tyre(row.compound)}</td></tr>'
                        for row in at.itertuples())
                    html(f'<div style="max-height:600px;overflow-y:auto"><table class="pt"><tr><th>Pos</th><th>Driver</th>'
                         f'<th class="num">Gap</th><th style="text-align:center">Tyre</th></tr>{rows}</table></div>')
            with r:
                with panel():
                    hdr("Lap chart", "Position every lap · shaded = Safety Car / VSC / red flag · ● = pit stop · dotted = replay lap")
                    final = pos.sort_values("lap").groupby("abbreviation").tail(1).sort_values(["lap", "position"], ascending=[False, True])
                    top_n = final.abbreviation.tolist()
                    t_play, t_static = st.tabs(["▶  Play the race", f"Lap chart · lap {L}"])
                    with t_play:
                        show(replay_animation(pos, sc[sc].index.tolist(), top_n, maxlap))
                    with t_static:
                        fig = go.Figure()
                        for lap in sc[sc].index:
                            fig.add_vrect(x0=lap - .5, x1=lap + .5, fillcolor="#FFD12E", opacity=.10, line_width=0)
                        seen = set()
                        for drv in top_n:
                            g = pos[pos.abbreviation == drv]
                            team = g.team.iloc[0]
                            dash = "dot" if team in seen else "solid"
                            seen.add(team)
                            col = TEAM_COLORS.get(team, "#888")
                            fig.add_trace(go.Scatter(x=g.lap, y=g.position, mode="lines", name=drv,
                                                     line=dict(color=col, width=2.4, dash=dash),
                                                     hovertemplate=f"<b>{drv}</b> ({team})<br>lap %{{x}} · P%{{y}}<extra></extra>"))
                            pits = g[g.is_pit_in_lap]
                            fig.add_trace(go.Scatter(x=pits.lap, y=pits.position, mode="markers", showlegend=False,
                                                     marker=dict(color=col, size=8, line=dict(color="#fff", width=1)), hoverinfo="skip"))
                            last = g.iloc[-1]
                            fig.add_annotation(x=last.lap, y=last.position, text=f" {drv}", showarrow=False, xanchor="left",
                                               font=dict(size=10, color=col))
                        fig.add_vline(x=L, line_color="#fff", line_dash="dot", opacity=.55)
                        fig.update_yaxes(autorange="reversed", dtick=1, title="position")
                        fig.update_xaxes(title="lap")
                        show(style(fig, "", 610, legend=False))

            l, r = st.columns([1.6, 1])
            with l:
                with panel():
                    hdr("Lap-time trace", "Compare race pace lap by lap (compound in hover).")
                    sel = st.multiselect("Drivers", top_n, default=top_n[:3], key="trace")
                    tr = story[story.abbreviation.isin(sel) & story.lap_time_s.notna()]
                    if not tr.empty:
                        lim = tr.lap_time_s.quantile(.95) * 1.02
                        fig = px.line(tr[tr.lap_time_s < lim], x="lap", y="lap_time_s", color="abbreviation", markers=True,
                                      hover_data={"compound": True, "stint": True},
                                      color_discrete_sequence=["#3A6FF7", "#FF8000", RED, "#27F4D2", "#FFD12E", "#fff"])
                        fig.add_vline(x=L, line_color="#fff", line_dash="dot", opacity=.4)
                        fig.update_yaxes(title="lap time (s)"); fig.update_xaxes(title="lap")
                        show(style(fig, "", 380))
            with r:
                with panel():
                    hdr("Race insights", "Computed from the lap table for the selected race.")
                    timed = story.dropna(subset=["lap_time_s"])
                    if not timed.empty:
                        flr = timed.loc[timed.lap_time_s.idxmin()]
                        html(f'<div class="ins-top"><span style="color:#FFD12E">{icon("bulb", 34)}</span>'
                             f'<div><em>{flr.abbreviation}</em> set the fastest lap — <em>{lapfmt(flr.lap_time_s)}</em> on lap {int(flr.lap)}</div></div>')
                    ps = pos.sort_values("lap")
                    gained = (ps.groupby("abbreviation").position.first() - ps.groupby("abbreviation").position.last()).sort_values()
                    facts = []
                    if len(gained):
                        facts.append(f"<b>{gained.index[-1]}</b> was the biggest mover: {int(gained.iloc[-1]):+d} places from lap 1 to the flag.")
                    facts.append(f"<b>{int(story.is_pit_in_lap.sum())}</b> pit stops across the field.")
                    facts.append(f"<b>{int(sc.sum())}</b> laps run under Safety Car / VSC / red flag.")
                    comp = story.compound[story.compound.notna() & (story.compound != "UNKNOWN")].value_counts()
                    if len(comp):
                        facts.append(f"Most-used compound: <b>{comp.index[0].title()}</b> ({100 * comp.iloc[0] / comp.sum():.0f}% of laps).")
                    pace = story.dropna(subset=["pace_gap_pct"]).groupby("abbreviation").pace_gap_pct.median().sort_values()
                    if len(pace):
                        facts.append(f"Best median race pace: <b>{pace.index[0]}</b> ({pace.iloc[0]:.2f}% off the fastest lap).")
                    html("".join(f'<div class="ins-li"><span style="color:#2BD67B">{icon("check", 20)}</span><div>{t}</div></div>' for t in facts))

# =========================================================================== #
# 6. CIRCUITS
# =========================================================================== #
elif page == PAGES[5]:
    page_head("Circuits", "Speed, chaos and cost — every Grand Prix venue in the selection.")
    ci = agg_circuits(f)
    if ci.empty:
        st.info("No Grand Prix circuits for this selection.")
    else:
        with panel():
            hdr("Circuit DNA", "Speed vs safety-car risk; bubble size = track-limit deletions per 1,000 competitive laps.")
            ci2 = ci.dropna(subset=["avg_trap_kph", "neutralised_pct"]).copy()
            ci2["tl"] = ci2.track_limits_per_1k.fillna(0) + 1
            fig = px.scatter(ci2, x="avg_trap_kph", y="neutralised_pct", size="tl", color="circuit_type", text="circuit",
                             color_discrete_map={"Street": RED, "Permanent": "#27F4D2"}, size_max=42,
                             hover_data={"track_limits_per_1k": True, "median_pit_s": True, "tl": False, "country": True})
            fig.update_traces(textposition="top center", textfont=dict(size=9, color="#ddd"),
                              marker=dict(opacity=.8, line=dict(width=1, color="#000")))
            fig.update_xaxes(title="avg race speed trap (km/h)"); fig.update_yaxes(title="% race laps under SC/VSC/red")
            show(style(fig, "", 540))
        l, r = st.columns(2)
        with l:
            with panel():
                hdr("Track-limits hotspots")
                t = ci.sort_values("track_limits_per_1k", ascending=True).tail(12)
                fig = px.bar(t, x="track_limits_per_1k", y="circuit", orientation="h", color="circuit_type",
                             color_discrete_map={"Street": RED, "Permanent": "#27F4D2"}, text="track_limits_per_1k")
                fig.update_xaxes(title="deleted laps / 1,000 competitive laps"); fig.update_yaxes(title=None)
                show(style(fig, "", 430))
        with r:
            with panel():
                hdr("Pit-lane cost by venue")
                t = ci.dropna(subset=["median_pit_s"]).sort_values("median_pit_s")
                fig = px.bar(t, x="circuit", y="median_pit_s", color="circuit_type",
                             color_discrete_map={"Street": RED, "Permanent": "#27F4D2"})
                fig.update_xaxes(title=None, tickangle=-45)
                fig.update_yaxes(title="median pit-lane time (s)", range=[15, t.median_pit_s.max() + 2])
                show(style(fig, "", 430))
        with panel():
            hdr("Circuit table")
            table(ci.rename(columns=lambda c: c.replace("_", " ")))

# =========================================================================== #
# 7. DRIVER DNA — clustering (bonus)
# =========================================================================== #
elif page == PAGES[6]:
    page_head("Driver DNA", "PySpark MLlib K-Means on driver × Grand Prix weekends — results from the notebook's Bonus section.")
    assign, prof, ks = load_clusters(cluster_stamp())
    if assign is None:
        st.info("Clustering results not found. Run the **Bonus — K-Means clustering** cells at the end of the notebook: "
                "they save `outputs/clusters.csv`, `outputs/cluster_profiles.csv` and `outputs/cluster_k.csv`, then refresh this page.")
    else:
        # the notebook keys weekends by season + round; add the event id so the Grand Prix filter works too
        a = assign.merge(ev[["season", "round", "event"]].drop_duplicates(), on=["season", "round"], how="left")
        a = a[a.season.isin(f.seasons)]
        if f.events:
            a = a[a.event.isin(f.events)]
        if f.teams:
            a = a[a.team.isin(f.teams)]
        names = prof.sort_values("cluster")["name"].tolist()
        palette = dict(zip(names, ["#E10600", "#27F4D2", "#FFD12E", "#FF8A3D", "#6692FF", "#C77DFF", "#2BD67B", "#FF87BC"]))
        cc = st.columns(len(prof))
        for col, row in zip(cc, prof.sort_values("size", ascending=False).itertuples()):
            n = int((a["name"] == row.name).sum())
            kpi(col, row.name, f"{n:,}", f"{row.share_pct:.0f}% of all weekends", palette.get(row.name, RED), "helmet")
        st.write("")
        l, r = st.columns([1.5, 1])
        with l:
            with panel():
                hdr("Weekend map", f"K = {len(prof)} · {len(a):,} weekends in view")
                fig = px.scatter(a, x="quali_pos", y="race_pace_pos", color="name", color_discrete_map=palette,
                                 labels={"name": "cluster"},
                                 hover_data={"abbreviation": True, "season": True, "grand_prix": True, "places_gained": True,
                                             "consistency_cv": ":.2f", "track_limits": True},
                                 opacity=.75)
                fig.update_traces(marker=dict(size=8, line=dict(width=.5, color="#000")))
                fig.update_xaxes(title="qualifying position (0 = pole → 1 = last)")
                fig.update_yaxes(title="race-pace position (0 = best → 1 = worst)")
                show(style(fig, "", 540))
        with r:
            with panel():
                hdr("Cluster sizes")
                sz = a["name"].value_counts().reset_index()
                sz.columns = ["cluster", "weekends"]
                fig = px.bar(sz, x="weekends", y="cluster", orientation="h", color="cluster", color_discrete_map=palette, text="weekends")
                fig.update_yaxes(title=None, categoryorder="total ascending")
                show(style(fig, "", 230, legend=False))
            with panel():
                hdr("Driver weekend DNA")
                drv = st.selectbox("Driver profile", sorted(a.abbreviation.unique()))
                dd = a[a.abbreviation == drv]["name"].value_counts(normalize=True).mul(100).round(1).reset_index()
                dd.columns = ["cluster", "pct"]
                fig = px.bar(dd, x="pct", y="cluster", orientation="h", color="cluster", color_discrete_map=palette, text="pct")
                fig.update_yaxes(title=None); fig.update_xaxes(title="% of the driver's weekends")
                show(style(fig, "", 220, legend=False))
        l2, r2 = st.columns([1, 2.2])
        with l2:
            with panel():
                hdr("Choosing K", "silhouette score for each K tried (higher = better separated)")
                if ks is not None:
                    fig = px.line(ks, x="k", y="silhouette", markers=True)
                    fig.update_traces(line_color=RED, marker=dict(size=9))
                    fig.add_vline(x=len(prof), line_dash="dash", line_color="#888", annotation_text=f"chosen K = {len(prof)}")
                    fig.update_xaxes(title="K (number of clusters)", dtick=1); fig.update_yaxes(title="silhouette")
                    show(style(fig, "", 300, legend=False))
        with r2:
            with panel():
                hdr("Cluster profiles & how to use them", "average feature values per cluster")
                t = prof.sort_values("size", ascending=False).drop(columns="cluster").rename(columns={
                    "name": "cluster", "share_pct": "share %", "quali_pos": "quali pos (0–1)", "race_pace_pos": "race pace pos (0–1)",
                    "consistency_cv": "lap-time CV %", "places_gained": "places gained", "track_limits": "track-limit deletions",
                    "use": "business use"})
                table(t[[c for c in ["cluster", "size", "share %", "quali pos (0–1)", "race pace pos (0–1)", "lap-time CV %",
                                     "places gained", "track-limit deletions", "business use"] if c in t.columns]])

# =========================================================================== #
# 8. INSIGHTS
# =========================================================================== #
elif page == PAGES[7]:
    page_head("Insights", "Key findings from the notebook on the full 2018-2026 dataset — evidence in Q-numbers.",
              '<span class="flagwave"></span>')
    ins = [
        ("4.45%", "Grid spread doubled", "Median qualifying spread fastest→slowest team fell from 4.43% (2019) to 1.82% (2025), then jumped to 4.45% in 2026 after the regulation reset (Q4)."),
        ("+2.14 s", "Slower 2026 cars", "At the 21 circuits raced in 2025 and 2026, the median 2026 pole lap is 2.14 s slower, with a 2.2 km/h lower race speed-trap median (Q10)."),
        ("15 / 23", "Mercedes benchmark", "Mercedes took 15 of 23 2026 poles (ANT 8, RUS 7) and stayed within 0.25% of pole every month from July to December (Q5, Q6)."),
        ("27.3%", "Softs are race tyres", "Share of clean 2026 race laps on SOFT, up from 12.6% in 2025 and 7.0% in 2024 (Q2)."),
        ("14.2%", "Street = chaos", "Race laps neutralised on street circuits vs 10.6% on permanent tracks (Q9)."),
        ("13.0 s", "Pit-stop cost varies", "Median pit-lane time ranges from 18.6 s at Albert Park to 31.6 s at Madring, so the price of a stop depends on the circuit (Q3)."),
    ]
    with panel():
        hdr("Key insights")
        for ri, row in enumerate([ins[:3], ins[3:]]):
            cols = st.columns(3)
            for ci_, (col, (num, h4, p)) in enumerate(zip(cols, row)):
                hot = " hot" if ri == 0 and ci_ == 0 else ""
                col.markdown(f'<div class="card{hot}"><div class="num">{num}</div><h4>{h4}</h4><p>{p}</p></div>', unsafe_allow_html=True)
            st.write("")
    with panel():
        hdr("Recommendations")
        recs = [
            ("Track-limits programme", "In 2026 Aston Martin (23.4) and Williams (22.0) lose ~3× more laps per 1,000 than Cadillac (7.9). Simulator work on Madring, Lusail, COTA, Algarve & Red Bull Ring exits (20–26 / 1k); target ≤ 12 / 1k (Q1, Q3)."),
            ("Invest in the pit crew", "Cadillac's 2026 median pit-lane time (25.8 s) is 1.9 s slower than Audi's (23.9 s): × 1.5–2 stops = 3–4 s per race, more than many upgrade packages deliver (Q1)."),
            ("Circuit-specific strategy", "Where > 10% of race laps are neutralised (Albert Park 14.0%, Jeddah 12.8%, Silverstone 11.6%, Baku, Las Vegas) keep an SC pit window open; at ~2% (Hungaroring) commit to the optimal stop (Q3)."),
            ("Plan soft stints in 2026", "2026 soft stints average 13.2 laps and the soft loses only ~0.01 s/lap between laps 11 and 30, so a soft opening stint is a mainstream option (Q2, Q7)."),
        ]
        cols = st.columns(4)
        for col, (h4, p) in zip(cols, recs):
            col.markdown(f'<div class="card"><span style="color:#2BD67B">{icon("check", 22)}</span><h4>{h4}</h4><p>{p}</p></div>',
                         unsafe_allow_html=True)
    with panel():
        hdr("KPI glossary & limitations")
        st.markdown("""
- **Pace gap %** = lap time ÷ fastest lap of the same session − 1 (normalises across circuits). **Clean lap** = green flag, no pit, not deleted, not an IQR outlier, not testing.
- **Driver ratings** (Drivers page) are percentile ranks vs the whole field, mapped to 60–99: qualifying = avg quali rank, race pace = median clean race-lap gap, consistency = std-dev of that gap, racecraft = avg places gained, teammate = quali H2H win %, discipline = track-limit deletions per 1,000 laps.
- **Track-limits rate** uses qualifying, sprint and race laps only — the 2026 feed also logs practice deletions that earlier seasons do not.
- No telemetry, weather or fuel data: degradation is *net* of fuel burn. No grid positions: places gained are counted from the end of lap 1. Replay gaps are summed lap-time differences.
- Session dates come from the official calendar join (± 1 day for Friday/Saturday sessions); driver → team mapping covers race-seat drivers.
""")