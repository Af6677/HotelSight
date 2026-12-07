"""Shared, cached loaders, page styling and chart helpers for every dashboard page."""
from __future__ import annotations

import base64
import functools
import json
import os
import random
import re
import sys
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitAPIException

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hotelsight import currency, results            # noqa: E402
from hotelsight import waterfall as wf              # noqa: E402
from hotelsight.contract import FRIENDLY_NAME, country_names, input_ranges   # noqa: E402
from hotelsight.pipeline import DeployedModel       # noqa: E402

ASSETS = ROOT / "assets"

# Data colours, checked with the dataviz palette validator on a white surface. Each one has a single meaning:
STAY = "#2A78D6"      # "lowers cancellation risk" / likely to stay / primary series
CANCEL = "#E34948"    # "raises cancellation risk" / likely to cancel
SECOND = "#B7791F"    # second series, where the series has nothing to do with risk
FADED = "#CBD5E1"     # de-emphasised series
TOTAL = "#8492A6"     # a score drawn from zero (waterfall start and end), not a push up or down
INK = "#0F1B2D"
MUTED = "#55637A"
SEQ = ["#CDE2FB", "#9EC5F4", "#6DA7EC", "#3987E5", "#256ABF", "#184F95", "#0D366B"]   # one hue, light to dark
BAR = "#2F6FB5"       # every single-series chart uses this one colour; red and blue only where they carry meaning
OUTCOME = alt.Scale(domain=["Likely to cancel", "Likely to stay"], range=[CANCEL, STAY])
# Charts use installed fonts only: Vega measures label widths at render time, before a web font such as
# the page's Inter has loaded, which clips long axis labels and overlaps legend entries.
FONT = "Segoe UI, Helvetica Neue, Arial, sans-serif"

CSS = """
<style>
/* HotelSight design system: one typeface, neutral greys, one navy accent, red only for risk and green only for good.
   Flat panels with hairline borders; status is shown with thin rules and dots, not icons or tinted boxes. */
:root { --ink:#101828; --ink-2:#344054; --muted:#667085; --line:#E4E7EC; --line-strong:#D0D5DD; --field:#98A2B3;
        --bg:#F5F6F8; --surface:#FFFFFF; --subtle:#F9FAFB; --side:#0F1E33;
        --accent:#1F4E8C; --accent-dark:#173B6B; --accent-soft:#EEF3FA; --coral:#C4320A; --coral-soft:#FEF3F2;
        --coral-ink:#B42318; --slate-soft:#F2F4F7; --good:#067647; --good-ink:#067647; --good-soft:#ECFDF3;
        --track:#EAECF0; --on-accent:#FFFFFF; --radius:6px;
        --font:Inter, "Segoe UI", system-ui, sans-serif; --heading:Inter, "Segoe UI", system-ui, sans-serif; }
[data-testid="stMainBlockContainer"] { padding: 1.5rem 2rem 1.5rem; max-width: 1320px; margin: 0 auto; }
[data-testid="stHeader"] { background: transparent; }
.hs-ico { font-family: "Material Symbols Rounded"; font-weight: normal; font-style: normal; font-size: 18px;
          line-height: 1; letter-spacing: normal; text-transform: none; display: inline-block; white-space: nowrap;
          direction: ltr; font-feature-settings: "liga"; -webkit-font-smoothing: antialiased; vertical-align: middle; }
[data-testid="stMain"] { font-variant-numeric: tabular-nums; }

/* page header: area, title, one line of context */
.hs-page { margin: 0 0 2px; }
.hs-kicker { font-size: 12px; font-weight: 500; color: var(--muted); margin-bottom: 4px; letter-spacing: .01em; }
.hs-page h1 { font-family: var(--heading); font-size: 22px; line-height: 1.3; font-weight: 600; letter-spacing: -.015em;
              color: var(--ink); margin: 0; padding: 0; }
.hs-page p { margin: 4px 0 0; font-size: 13.5px; line-height: 1.5; color: var(--muted); max-width: 760px; }
.hs-stamp { display: flex; align-items: center; gap: 6px; margin: 8px 0 0; font-size: 12px; color: var(--muted); }
.hs-stamp .hs-ico { font-size: 14px; }

/* section headings: small capitals on a hairline, like a printed report */
.hs-section { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 12px; margin: 26px 0 2px !important;
              padding-bottom: 7px; border-bottom: 1px solid var(--line); }
.hs-section h2 { font-family: var(--heading); font-size: 12px; line-height: 1.4; font-weight: 600; letter-spacing: .07em;
                 text-transform: uppercase; color: var(--ink-2); margin: 0; padding: 0; }
.hs-section span { font-size: 12.5px; color: var(--muted); }

/* panels */
[data-testid="stForm"], [class*="st-key-card"] { background: var(--surface); border: 1px solid var(--line) !important;
                                                 border-radius: var(--radius); box-shadow: none; }
[data-testid="stForm"] { padding: 18px 20px 20px; }
[class*="st-key-card"] { padding: 14px 16px 16px; }
.hs-card-title { font-family: var(--heading); font-size: 14px; font-weight: 600; letter-spacing: -.005em; color: var(--ink);
                 margin-bottom: 8px; line-height: 1.4; }
.hs-card-title .hs-ico { display: none; }
.hs-card-q { font-size: 12.5px; line-height: 1.4; color: var(--muted); margin: -5px 0 10px; }
.hs-card-title small { font-weight: 400; font-size: 12.5px; color: var(--muted); letter-spacing: 0; margin-left: 6px; }
.hs-sub { font-size: 11.5px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: var(--muted);
          margin: 16px 0 6px; }
.hs-step { display: flex; align-items: center; gap: 8px; font-family: var(--heading); font-weight: 600; font-size: 14px;
           color: var(--ink); margin: 2px 0 -6px; }
.hs-step .hs-ico { color: var(--accent); font-size: 18px; }

/* the one-line reading of a chart: plain text on a thin rule, no tinted box */
.hs-take { display: block; font-size: 13px; line-height: 1.55; color: var(--ink-2); background: var(--subtle);
           border: 1px solid var(--line); border-radius: var(--radius); padding: 9px 12px; margin: 2px 0 14px; }
.hs-take .hs-ico { display: none; }
.hs-take b { font-weight: 600; color: var(--ink); }

/* number cards */
[data-testid="stMetric"] { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
                           padding: 12px 14px 11px; box-shadow: none; min-height: 92px; box-sizing: border-box; }
[data-testid="stMetric"] > div { padding: 0; }
[data-testid="stMetricLabel"] p { font-size: 12.5px; font-weight: 500; color: var(--muted); }
[data-testid="stMetricValue"] { font-family: var(--heading); font-size: 24px; line-height: 1.3; font-weight: 600;
                                letter-spacing: -.02em; color: var(--ink); font-variant-numeric: tabular-nums; }
[data-testid="stMetricDelta"] { background: transparent !important; padding: 0 !important; color: var(--muted) !important;
                                font-size: 12px; }
[data-testid="stMetricDelta"] svg { display: none; }
@media (max-width: 1180px) { [data-testid="stMetricValue"] { font-size: 21px; } }
[data-testid="stMetric"] { position: relative; }
[class*="st-key-kpi"] [data-testid="stMetric"]::after { font-family: "Material Symbols Rounded"; font-size: 18px; line-height: 1;
  font-feature-settings: "liga"; -webkit-font-smoothing: antialiased; position: absolute; top: 11px; right: 12px;
  color: var(--field); }
[class*="st-key-kpi"] [data-testid="stMetricLabel"] { padding-right: 26px; }
[class*="st-key-kpi"] [data-testid="stColumn"].hs-risk [data-testid="stMetric"] { border-top: 2px solid var(--coral); }
[class*="st-key-card"] [data-testid="stMetric"] { border: none; box-shadow: none; padding: 0; background: transparent; min-height: 0; }
.st-key-card_risk [data-testid="stMetricValue"] { font-size: 38px; line-height: 1.1; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * { color: var(--muted) !important; opacity: 1 !important; }
[data-testid="stCaptionContainer"] p { font-size: 12px; line-height: 1.5; }

/* lists of findings and recommendations: rows with a status dot */
.hs-alerts { display: flex; flex-direction: column; }
.hs-alert { display: flex; gap: 10px; align-items: baseline; font-size: 13px; color: var(--ink-2); line-height: 1.5;
            padding: 9px 0; border-bottom: 1px solid var(--line); background: none; border-radius: 0; }
.hs-alert:last-child { border-bottom: none; }
.hs-alert .hs-ico { display: none; }
.hs-alert::before { content: ""; flex: 0 0 6px; width: 6px; height: 6px; border-radius: 50%; background: var(--field);
                    transform: translateY(-2px); }
.hs-alert b { color: var(--ink); font-weight: 600; }
/* a list row with a heading line and a plain description under it */
.hs-alert .hs-it { display: block; font-weight: 600; color: var(--ink); margin-bottom: 2px; }
.hs-alert .hs-id { display: block; color: var(--ink-2); }
.hs-alert .hs-it small { font-weight: 400; color: var(--muted); font-size: 12px; margin-left: 4px; }
/* finding cards: title, then what was found, then the action in its own labelled block */
.hs-find .hs-card-title { font-size: 15px; margin-bottom: 8px; }
.hs-find .hs-card-title .hs-ico { display: none; }
.hs-find p { margin: 0 0 12px; font-size: 13px; color: var(--ink-2); line-height: 1.6; }
.hs-find p b { font-weight: 600; color: var(--ink); }
.hs-find .hs-act { border-top: 1px solid var(--line); padding-top: 10px; font-size: 13px; line-height: 1.55;
                   color: var(--ink); }
.hs-label { display: block; font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
            color: var(--accent); margin-bottom: 3px; }
.hs-note { display: flex; gap: 8px; align-items: flex-start; background: var(--subtle); border: 1px solid var(--line);
           border-radius: var(--radius); padding: 9px 12px; font-size: 12.5px; color: var(--ink-2); line-height: 1.5; }
.hs-note .hs-ico { color: var(--muted); font-size: 16px; }

/* overview title bar actions */
.st-key-ov_actions [data-testid="stPageLink"] a { justify-content: center; padding: 6px 14px; border-radius: var(--radius);
  border: 1px solid var(--line-strong); background: var(--surface); }
.st-key-ov_actions [data-testid="stPageLink"] a:hover { border-color: var(--accent); text-decoration: none; }
.st-key-ov_primary [data-testid="stPageLink"] a { background: var(--accent); border-color: var(--accent); }
.st-key-ov_primary [data-testid="stPageLink"] p, .st-key-ov_primary [data-testid="stIconMaterial"] { color: var(--on-accent) !important; }
.st-key-ov_primary [data-testid="stPageLink"] a:hover { background: var(--accent-dark); }

/* streamlit elements */
[data-testid="stExpander"] details { background: var(--surface); border-color: var(--line); border-radius: var(--radius); }
[data-testid="stExpander"] summary p { font-weight: 500; font-size: 13.5px; }
[data-testid="stTabs"] button p { font-weight: 500; font-size: 13.5px; }
[data-testid="stTabs"] [role="tablist"] { border-bottom-color: var(--line); gap: 28px; }
[data-testid="stTabs"] [role="tab"] { padding-left: 2px; padding-right: 2px; }
[data-testid="stMultiSelectTagsContainer"] [data-tag] { background: var(--slate-soft) !important;
  border: 1px solid var(--line-strong) !important; }
[data-testid="stMultiSelectTagsContainer"] [data-tag] > span,
[data-testid="stMultiSelectTagsContainer"] [data-tag] button { color: var(--ink-2) !important; }
[data-testid="stMultiSelectTagsContainer"] [data-tag] svg { fill: var(--ink-2) !important; color: var(--ink-2) !important; }
[data-testid="stTabs"] [role="tab"] .hs-ico, [data-testid="stTabs"] [role="tab"] [data-testid="stIconMaterial"] { display: none; }
[data-testid="stDataFrame"] { border-radius: var(--radius); border-color: var(--line); }
[data-testid="stFileUploaderDropzone"] { background: var(--subtle); border: 1px dashed var(--field); border-radius: var(--radius); }
hr { border-color: var(--line) !important; }
[data-testid="stLayoutWrapper"]:has(> .st-key-form_actions) { position: sticky; bottom: 0; z-index: 5; background: var(--surface);
  width: calc(100% + 40px); max-width: none; margin: 2px -20px -20px; padding: 12px 20px; box-sizing: border-box;
  border-top: 1px solid var(--line); border-radius: 0 0 var(--radius) var(--radius); }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] { font-weight: 600;
  transition: background-color .15s ease; }
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {
  background: var(--accent-dark); border-color: var(--accent-dark); color: #fff; }
[data-testid="stBaseButton-secondary"] { font-weight: 500; }
[data-testid="stPageLink"] p { font-weight: 500; color: var(--accent); font-size: 13.5px; }
[data-testid="stPageLink"] a { padding-left: 0; }
[data-testid="stPageLink"] a:hover { background: transparent; text-decoration: underline; text-decoration-color: var(--accent); }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }

/* reservation result */
[data-testid="stLayoutWrapper"]:has(> .st-key-result_panel) { position: sticky; top: 1rem; align-self: flex-start; width: 100%; }
@media (max-width: 1180px) {
  [data-testid="stLayoutWrapper"]:has(> .st-key-result_panel) { position: static; }
  [data-testid="stHorizontalBlock"]:has(.st-key-result_panel) { flex-direction: column; }
  [data-testid="stHorizontalBlock"]:has(.st-key-result_panel) > [data-testid="stColumn"] { width: 100%; flex: 1 1 auto; }
}
.hs-empty { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 6px; padding: 44px 24px; }
.hs-empty .hs-ico { font-size: 26px; color: var(--muted); background: var(--slate-soft); width: 52px; height: 52px; border-radius: 50%;
                    display: flex; align-items: center; justify-content: center; margin-bottom: 6px; }
.hs-empty b { font-family: var(--heading); font-size: 15px; font-weight: 600; color: var(--ink); }
.hs-empty span { font-size: 13.5px; line-height: 1.5; color: var(--muted); max-width: 330px; }
.hs-res-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: wrap; margin-bottom: 2px; }
.hs-res-title { font-family: var(--heading); font-size: 15px; color: var(--ink); font-weight: 600; line-height: 1.3; }
.hs-res-sub { font-size: 12.5px; color: var(--muted); }
.hs-badge { display: inline-flex; align-items: center; gap: 4px; font-size: 11.5px; font-weight: 600; color: var(--ink-2);
            background: transparent; border: 1px solid var(--line-strong); border-radius: 4px; padding: 2px 7px; white-space: nowrap; }
.hs-badge .hs-ico { display: none; }
.hs-verdict { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; font-size: 13px; white-space: nowrap;
              padding: 3px 10px; border-radius: 4px; margin-top: 6px; }
.hs-verdict .hs-ico { display: none; }
.hs-verdict::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.hs-verdict.hi { background: var(--coral-soft); color: var(--coral-ink); }
.hs-verdict.lo { background: var(--accent-soft); color: var(--accent); }
.hs-dial img { margin-left: auto; }
.hs-timeline { display: grid; grid-template-columns: auto minmax(24px, 1fr) auto minmax(24px, 1fr) auto; align-items: center;
               gap: 8px; margin: 2px 0 14px; }
.hs-tl-node .lbl { font-size: 11.5px; color: var(--muted); }
.hs-tl-node .date { font-size: 14px; font-weight: 600; color: var(--ink); white-space: nowrap; }
.hs-tl-node .day { font-size: 11.5px; color: var(--muted); }
.hs-tl-line { height: 1px; background: var(--line); }
.st-key-card_stay { container-type: inline-size; }
@container (max-width: 400px) {
  .hs-timeline { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .hs-tl-line { display: none; }
  .hs-tl-node .date { white-space: normal; }
  .st-key-card_stay .hs-facts { grid-template-columns: minmax(0, 1fr); }
}
.hs-facts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 20px; }
.hs-fact { display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; border-top: 1px solid var(--line); font-size: 13px; }
.hs-fact span { color: var(--muted); white-space: nowrap; }
.hs-fact b { color: var(--ink); font-weight: 600; text-align: right; overflow-wrap: anywhere; }
.hs-list-title { display: flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 600; letter-spacing: .06em;
                 text-transform: uppercase; color: var(--muted); margin: 4px 0 2px; }
.hs-list-title .hs-ico { font-size: 15px; }
.hs-list-title.up .hs-ico { color: var(--coral); } .hs-list-title.down .hs-ico { color: var(--accent); }
.hs-drivers { list-style: none; padding: 0 !important; margin: 0 0 10px !important; }
.hs-drivers:last-child { margin-bottom: 0 !important; }
.hs-drivers li { display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; margin: 0 !important; font-size: 13px;
                 color: var(--ink-2); border-bottom: 1px solid var(--line); }
.hs-drivers li:last-child { border-bottom: none; }
.hs-drivers li b { font-variant-numeric: tabular-nums; color: var(--ink); font-weight: 600; }

/* method page */
div.hs-steps { counter-reset: s; display: flex; flex-direction: column; gap: 10px; margin: 0 0 12px; }
div.hs-steps div { display: grid; grid-template-columns: 24px 1fr; gap: 10px; align-items: start; font-size: 13px; line-height: 1.45; color: var(--muted); }
div.hs-steps div::before { counter-increment: s; content: counter(s); width: 22px; height: 22px; border-radius: 50%; font-size: 11.5px;
                           border: 1px solid var(--line-strong); color: var(--ink-2); font-weight: 600; display: flex;
                           align-items: center; justify-content: center; }
div.hs-steps b { display: block; color: var(--ink); font-weight: 600; }
.hs-flow { display: flex; flex-wrap: wrap; align-items: stretch; gap: 6px; margin: 6px 0 4px; }
.hs-flow .node { flex: 1 1 96px; min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
                 padding: 10px 12px; }
.hs-flow .node b { display: block; color: var(--ink); font-size: 13px; font-weight: 600; }
.hs-flow .node small { color: var(--muted); font-size: 11.5px; }
.hs-flow .arrow { align-self: center; color: var(--field); font-size: 16px; }
dl.hs-kv { display: grid; grid-template-columns: auto 1fr; font-size: 13px; margin: 0 !important; padding: 0 !important; }
dl.hs-kv dt, dl.hs-kv dd { margin: 0 !important; padding: 6px 0 !important; border-top: 1px solid var(--line); }
dl.hs-kv dt { color: var(--muted); font-weight: 400; }
dl.hs-kv dd { color: var(--ink); font-weight: 600; text-align: right; overflow-wrap: anywhere; padding-left: 24px !important; }
dl.hs-kv code { font-size: 12px; color: var(--ink-2); background: transparent; padding: 0; }

/* action list: guest file */
.hs-guest { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.hs-guest h3 { font-family: var(--heading); font-size: 17px; line-height: 1.3; font-weight: 600; color: var(--ink); margin: 0; padding: 0; }
.hs-guest .who { font-size: 13.5px; color: var(--muted); }
.hs-chip { font-size: 11.5px; font-weight: 600; padding: 2px 8px; border-radius: 4px; white-space: nowrap;
           background: transparent; border: 1px solid var(--line-strong); color: var(--ink-2); }
.hs-chip.risk { color: var(--coral-ink); }
.hs-contact { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 13.5px; color: var(--ink); }
.hs-contact span { display: inline-flex; align-items: center; gap: 5px; }
.hs-contact .hs-ico { font-size: 16px; color: var(--muted); }
.hs-contact.none { color: var(--muted); font-size: 13px; line-height: 1.5; }
div.hs-kv { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px 16px; }
div.hs-kv > div { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
div.hs-kv .k { font-size: 11.5px; color: var(--muted); }
div.hs-kv .v { font-size: 13.5px; font-weight: 600; color: var(--ink); font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
table.hs-detail { width: 100%; border-collapse: collapse; font-size: 13px; }
table.hs-detail th, table.hs-detail td { padding: 7px 10px; border-bottom: 1px solid var(--line); text-align: left;
                                         vertical-align: top; }
table.hs-detail tr:last-child th, table.hs-detail tr:last-child td { border-bottom: none; }
table.hs-detail th { width: 18%; font-weight: 500; color: var(--muted); background: var(--subtle); white-space: nowrap; }
table.hs-detail td { width: 32%; font-weight: 600; color: var(--ink); }
.hs-detail-wrap { border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; }
.hs-why { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 5px; }
.hs-why li { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; line-height: 1.45; color: var(--ink-2); }
.hs-why .hs-ico { font-size: 16px; } .hs-why .up .hs-ico { color: var(--coral); } .hs-why .down .hs-ico { color: var(--good); }
ol.hs-steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; font-size: 13.5px;
              line-height: 1.5; color: var(--ink); }
.hs-script { background: var(--subtle); border: 1px solid var(--line); border-left: 2px solid var(--accent); border-radius: 4px;
             padding: 10px 12px; font-size: 13.5px; line-height: 1.6; color: var(--ink); }
/* action list: contact history as a small timeline, messages in normal text with a copy button */
ul.hs-log { list-style: none; margin: 0; padding: 0 0 0 14px; border-left: 2px solid var(--line);
            display: flex; flex-direction: column; gap: 10px; }
ul.hs-log li { position: relative; font-size: 13px; line-height: 1.45; color: var(--ink-2); }
ul.hs-log li::before { content: ""; position: absolute; left: -19px; top: 5px; width: 8px; height: 8px; border-radius: 50%;
                       background: var(--accent); box-shadow: 0 0 0 2px var(--surface); }
ul.hs-log .when { display: block; font-size: 11.5px; color: var(--muted); }
ul.hs-log .what b { color: var(--ink); font-weight: 600; }
ul.hs-log .note { color: var(--muted); }
.st-key-act_msgs [data-testid="stCode"] pre, .st-key-act_msgs [data-testid="stCode"] code {
  font-family: var(--font) !important; font-size: 13px !important; line-height: 1.6 !important;
  white-space: pre-wrap !important; background: var(--subtle) !important; color: var(--ink) !important; }
.st-key-act_msgs [data-testid="stCode"] pre { border: 1px solid var(--line); border-radius: 4px; }
.st-key-act_msgs [data-baseweb="tab-panel"] { padding-top: 10px; }
.st-key-act_record { background: var(--subtle); border: 1px solid var(--line); border-radius: var(--radius);
                     padding: 12px 14px 14px; }

/* sidebar */
[data-testid="stApp"]:not(:has([data-testid="stExpandSidebarButton"])) [data-testid="stSidebar"] {
  width: 248px !important; min-width: 248px !important; max-width: 248px !important; }
[data-testid="stSidebar"] > div, [data-testid="stSidebarContent"] { width: 100% !important; transform: none !important;
  left: 0 !important; }
[data-testid="stApp"]:has([data-testid="stExpandSidebarButton"]) [data-testid="stMainBlockContainer"] { padding-top: 3.75rem; }
[data-testid="stSidebarContent"] { display: flex; flex-direction: column; }
[data-testid="stSidebarUserContent"] { margin-top: auto; padding-bottom: 1rem; }
[data-testid="stNavSectionHeader"], [data-testid="stNavSectionHeader"] p { color: #7F8EA6 !important; font-size: 11px !important;
  font-weight: 600 !important; letter-spacing: .08em; text-transform: uppercase; }
[data-testid="stSidebarNavLink"] { border-radius: 4px; transition: background-color .15s ease; }
[data-testid="stSidebarNavLink"] p { font-size: 13.5px; }
[data-testid="stSidebarNavLink"]:hover { background: rgba(255,255,255,.05); }
[data-testid="stSidebarNavLink"][aria-current="page"] { background: rgba(255,255,255,.08) !important; box-shadow: inset 2px 0 0 #7FAAF0; }
[data-testid="stSidebarNavLink"][aria-current="page"] p { color: #fff !important; font-weight: 600; }
[data-testid="stSidebarNavLink"][aria-current="page"] [data-testid="stIconMaterial"] { color: #A9C4EE !important; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"], [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
  color: #8D9BB2 !important; }
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { font-size: 12.5px; }
.hs-side { border-top: 1px solid #22354F; padding-top: 12px; }
.hs-side b { display: block; color: #C9D3E2; font-size: 12px; font-weight: 500; }

/* footer */
.hs-footer { margin-top: 36px; padding-top: 12px; border-top: 1px solid var(--line); display: flex; justify-content: space-between;
             flex-wrap: wrap; gap: 4px 16px; font-size: 11.5px; color: var(--muted); }
</style>
"""

DARK_CSS = """
<style>
:root { --ink:#E7ECF3; --ink-2:#C5CEDB; --muted:#94A3B8; --line:#243247; --line-strong:#33445E; --field:#5B6B85;
        --bg:#0B1220; --surface:#111A2B; --subtle:#0E1626; --side:#080F1B;
        --accent:#7FAAF0; --accent-dark:#2F64B5; --accent-soft:rgba(127,170,240,.13); --coral:#F97066;
        --coral-soft:rgba(249,112,102,.13); --coral-ink:#FDA29B; --slate-soft:#1A2538; --good:#47CD89;
        --good-ink:#75E0A7; --good-soft:rgba(71,205,137,.12); --track:#1F2A3D; --on-accent:#FFFFFF; }
.st-key-ov_primary [data-testid="stPageLink"] a { background: #2F64B5; border-color: #2F64B5; }
.st-key-ov_primary [data-testid="stPageLink"] a:hover { background: #3A72C8; }
</style>
"""

LIGHT = {"ink": "#101828", "muted": "#667085", "grid": "#EEF0F3", "domain": "#D0D5DD", "surface": "#FFFFFF",
         "track": "#EAECF0", "total": "#F2F4F7"}
DARK = {"ink": "#E7ECF3", "muted": "#94A3B8", "grid": "#1C2738", "domain": "#33445E", "surface": "#111A2B",
        "track": "#1F2A3D", "total": "#1A2538"}
PAL = dict(LIGHT)            # the colours of the current run: charts, tables and drawn pictures read them


def set_palette(dark: bool):
    """Point the chart and table colours at the light or the dark palette for this run."""
    global INK, MUTED
    PAL.clear()
    PAL.update(DARK if dark else LIGHT)
    INK, MUTED = PAL["ink"], PAL["muted"]


PAGE_PATHS = ["/", "/predict", "/batch", "/insights", "/actions", "/performance_hotel", "/history", "/evaluation",
              "/explanations", "/method"]


def theme_control() -> bool:
    """The sidebar's Dark mode switch. Streamlit keeps the chosen theme in the browser, so the switch writes it there
    and reloads once; the page's own colours and the charts follow the same switch."""
    ss = st.session_state
    if "dark_mode" not in ss:
        ss["dark_mode"] = st.query_params.get("theme") == "dark"
    st.toggle("Dark mode", key="dark_mode", help="Switch between the light and the dark look of the dashboard.")
    dark = bool(ss["dark_mode"])
    want = "Dark" if dark else "Light"
    st.html("""<script>
(function () {
  const want = "%s";
  const el = document.querySelector('[data-testid="stApp"]') || document.body;
  const rgb = (getComputedStyle(el).backgroundColor.match(/[0-9.]+/g) || [255, 255, 255]).map(Number);
  const isDark = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2] < 128;
  if (isDark === (want === "Dark")) return;
  try {
    const last = sessionStorage.getItem("hs-theme-switch") || "";
    if (last.startsWith(want) && Date.now() - Number(last.split("|")[1]) < 15000) return;   // tried already
    sessionStorage.setItem("hs-theme-switch", want + "|" + Date.now());
    for (const p of new Set([location.pathname].concat(%s)))
      localStorage.setItem("stActiveTheme-" + p + "-v2", JSON.stringify(want));
  } catch (e) { return; }
  const u = new URL(location.href);
  u.searchParams.set("theme", want.toLowerCase());
  location.replace(u.toString());
})();
</script>""" % (want, json.dumps(PAGE_PATHS)), unsafe_allow_javascript=True)
    return dark


def icon(name: str, cls: str = "") -> str:
    """A Material Symbols icon (the font Streamlit already ships) for use inside st.html."""
    return f'<span class="hs-ico {cls}" aria-hidden="true">{escape(name)}</span>'


def svg_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def svg_img(svg: str, width: int, height: int, alt: str = "") -> str:
    """Inline SVG as an <img> data URI: st.html's sanitiser removes <svg> elements but keeps images."""
    return f'<img src="{svg_uri(svg)}" width="{width}" height="{height}" alt="{escape(alt)}" style="display:block">'


@functools.lru_cache(maxsize=1)
def css() -> str:
    return CSS


def apply_style(dark: bool = False):
    """Global CSS and the sidebar logo; called once per run from streamlit_app.py."""
    set_palette(dark)
    st.html(css())
    if dark:
        st.html(DARK_CSS)
    st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "logo_icon.svg"), size="large")


def page_header(area: str, title: str, subtitle: str):
    st.html(f'<div class="hs-page"><div class="hs-kicker">{escape(area)}</div><h1>{escape(title)}</h1><p>{subtitle}</p></div>')


def data_stamp():
    """One quiet line saying how fresh each data source is, shown under the title of the analysis pages."""
    from hotelsight import history
    d = booking_history()
    h = history.load()
    saved = (f"{len(h):,} saved predictions, last saved {h['created_at'].max():%d %b %Y, %H:%M}" if len(h)
             else "No saved predictions yet")
    st.html(f'<div class="hs-stamp">{icon("schedule")}<span>{saved} · Booking history '
            f'{d["arrival"].min():%b %Y} – {d["arrival"].max():%b %Y}</span></div>')


def section(title: str, note: str = ""):
    st.html(f'<div class="hs-section"><h2>{escape(title)}</h2><span>{escape(note)}</span></div>')


def kpis(key: str, icons: list[str], tones: dict | None = None):
    """Columns for a row of st.metric cards, each with a small grey icon (Material Symbols name) in its corner.
    Every card looks the same; tones is accepted for older callers and no longer changes the look."""
    rules = "".join(f'.st-key-kpi_{key} [data-testid="stColumn"]:nth-child({i + 1}) [data-testid="stMetric"]::after'
                    f'{{content:"{name}"}}' for i, name in enumerate(icons))
    st.html(f"<style>{rules}</style>")
    return st.container(key=f"kpi_{key}").columns(len(icons))


def takeaway(text: str, kind: str = "info"):
    """The one-line reading of a chart, in plain words, under its title. text may contain <b>.
    kind sets the colour of the thin rule beside it: info (navy), risk (red) or good (green)."""
    st.html(f'<div class="hs-take {kind}">{text}</div>')


def money_short(x_eur) -> str:
    """A short money figure for sentences, e.g. €1.97M or €45.3K, in the display currency."""
    v = float(to_display(x_eur))
    sym = euros(0).replace("0", "").replace(".", "").replace(",", "").strip()
    if abs(v) >= 1e6:
        return f"{sym}{v / 1e6:.2f}M"
    return f"{sym}{v / 1e3:.1f}K" if abs(v) >= 1e4 else euros(x_eur)


QUESTIONS = {   # the plain question each panel answers, shown in small grey type under its title
    "Room revenue, last 12 months": "How is revenue moving?",
    "Arrivals at risk by week": "Which weeks are at risk?",
    "Arrivals by time to arrival": "When do the reservations arrive?",
    "Risk concentration": "Where is the risk?",
    "Priority contacts": "Who should we call first?",
    "Recommended actions": "What should we do?",
    "Key findings": "What does the booking history tell us?",
    "Arrivals and cancellation risk over time": "When are the risky arrivals?",
    "Cancellation risk by segment": "Which reservations are riskiest?",
    "Reservations by risk band": "How many guests need a call?",
    "Main risk reasons and recommended actions": "Why are they at risk, and what should we do?",
    "Room revenue by month": "When do we earn the most?",
    "Expected room revenue by month": "When do we expect to earn the most?",
    "Average daily rate by month": "How do room prices change through the year?",
    "Expected average daily rate by month": "What room prices do we expect?",
    "Rooms sold per night": "Which nights are the busiest?",
    "Booking pickup by month booked": "When are bookings made?",
    "Length of stay": "How long do guests stay?",
    "Cancellation rate by month": "When do cancellations peak?",
    "Share likely to cancel by month": "When is the risk highest?",
    "Cancellation timing before arrival": "How early do guests cancel?",
    "Cancellation rate by booking lead time": "Do bookings made far ahead cancel more?",
    "Cancellation rate by deposit type": "Do deposits stop cancellations?",
    "Booking mix by channel": "Where do our bookings come from?",
    "Cancellation rate by channel": "Which channels are reliable?",
    "Bookings by guest country": "Where do our guests come from?",
    "Returning vs first-time guests": "Do returning guests cancel less?",
    "Cancellation rate by customer type": "Which type of customer cancels most?",
    "Travel agents by cancellation rate": "Which travel agents cancel most?",
    "Predicted vs actual cancellation rate by month": "Do the predictions follow the real pattern?",
    "Actual cancellation rate by risk band": "Do the risk bands mean what they say?",
    "Recommended steps": "What should we do for this guest?",
    "Overall importance of each detail": "Which details matter most?",
    "Effect of each value on the risk": "Which values raise or lower the risk?",
}


def card_title(title: str) -> str:
    """A panel's title, with the plain question it answers underneath when there is one."""
    q = QUESTIONS.get(title)
    return f'<div class="hs-card-title">{escape(title)}</div>' + (f'<div class="hs-card-q">{escape(q)}</div>' if q else "")


def chart_card(key: str, title: str, answer: str | None = None, kind: str = "info"):
    """A panel with a report-style title, the plain question it answers, and the answer in a soft box underneath.
    Use as a context manager."""
    box = st.container(key=key, height="stretch")
    with box:
        st.html(card_title(title))
        if answer:
            takeaway(answer, kind)
    return box


PICK_HINT = "Click a bar to open its details."


def clickable_chart(chart: alt.Chart, field: str, key: str, extra=(), height: int | None = None):
    """Draw a chart whose bars or points can be clicked, and return the clicked value of `field` (or None).

    A click is handled once: the chart is drawn fresh on the next run, so no bar stays selected and clicking the
    same bar again opens its details again. `extra` are layers drawn on top that are not clickable (labels,
    reference lines); build them from the chart before calling this."""
    turn = st.session_state.get(f"_pick_{key}", 0)
    pick = alt.selection_point(name="pick", fields=[field], on="click", clear=False)
    full = alt.layer(chart.add_params(pick), *extra) if extra else chart.add_params(pick)
    if height:
        full = full.properties(height=height)
    event = st.altair_chart(base_chart(full).configure_mark(cursor="pointer"), width="stretch", theme=None,
                            on_select="rerun", selection_mode="pick", key=f"{key}__{turn}")
    try:
        points = event.selection["pick"]
    except (AttributeError, KeyError, TypeError):
        return None
    value = points[0].get(field) if points else None
    if value is not None:
        st.session_state[f"_pick_{key}"] = turn + 1
    return value


def picked_row(event, key: str):
    """The row picked in a selectable st.dataframe, handled once like a chart click (see clickable_chart)."""
    rows = getattr(getattr(event, "selection", None), "rows", None)
    if rows:
        st.session_state[f"_pick_{key}"] = st.session_state.get(f"_pick_{key}", 0) + 1
        return rows[0]
    return None


def row_key(key: str) -> str:
    return f"{key}__{st.session_state.get(f'_pick_{key}', 0)}"


def details(title: str, note: str, body):
    """Open the details of a click in a pop-up window over the page. body() draws its content.
    Only one pop-up is ever open; closing it returns to the page as it was."""
    def show():
        if note:
            st.caption(note)
        body()
    st.dialog(title, width="large", on_dismiss="rerun")(show)()


def styled(df: pd.DataFrame):
    """A numbers table formatted from its column names, the same way everywhere:
    '... (MYR)' money in the display currency with thousands separators, '... %' a percentage, '... vs ... %' or
    '(pts)' a change with its sign, other numbers as whole numbers. Empty cells show a dash and Total rows are shaded."""
    code = currency_code()
    symbol = currency.CURRENCIES[code][1]
    fmt = {}
    for c in df.columns:
        name = str(c)
        if not pd.api.types.is_numeric_dtype(df[c]):
            continue
        if name.endswith(f"({code})"):
            digits = 2 if "ADR" in name or "rate" in name.lower() else 0
            fmt[c] = (lambda v, d=digits: f"{symbol}{v:,.{d}f}")
        elif name.endswith("(pts)"):
            fmt[c] = "{:+.1f} pts"
        elif name.endswith("%") and (" vs " in name or "change" in name.lower()):
            fmt[c] = "{:+.1f}%"
        elif name.endswith("%"):
            fmt[c] = "{:.1f}%"
        else:
            fmt[c] = "{:,.0f}"
    # Format to text here (empty cells as a dash), keep numbers right-aligned and shade the Total row.
    shown = df.copy()
    for c, f in fmt.items():
        shown[c] = [("—" if v is None or v != v else (f(v) if callable(f) else f.format(v))) for v in df[c]]
    first = df.columns[0] if len(df.columns) else None
    return (shown.style.set_properties(subset=list(fmt), **{"text-align": "right"})
            .apply(lambda r: [f"background-color: {PAL['total']}; font-weight: 700" if str(r[first]) == "Total" else ""
                              for _ in r], axis=1))


def numbers_panel(key: str, tables: dict, years: list, file_prefix: str,
                  label: str = "See all the numbers in this tab", note: str = ""):
    """One tidy place for the numbers behind a page's charts: pick a table and an arrival year, see one clean table.

    tables maps a table name to build(year) -> DataFrame, where year is None for all years. A builder may draw
    its own small control first (for example which measure to compare across years)."""
    names = list(tables)
    with st.expander(label, icon=":material/table_view:"):
        if note:
            st.caption(note)
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        name = c1.segmented_control("Table", names, default=names[0], key=f"{key}_table") or names[0]
        year = None
        if len(years) > 1:
            pick = c2.selectbox("Arrival year", ["All years"] + [str(y) for y in years], key=f"{key}_year")
            year = None if pick == "All years" else int(pick)
        df = tables[name](year)
        if df is None or df.empty:
            st.caption("No bookings for this table and year.")
            return
        st.dataframe(styled(df), hide_index=True, width="stretch", height=min(38 + 35 * len(df), 460))
        tag = name.lower().replace(" ", "_") + ("" if year is None else f"_{year}")
        st.download_button("Download this table (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{file_prefix}_{tag}.csv", mime="text/csv", icon=":material/download:",
                           key=f"dl_{key}")


def dash(values: pd.Series) -> pd.Series:
    """Missing text shown as a dash instead of the table's grey 'None'."""
    return values.where(values.notna() & (values.astype(str).str.strip() != ""), "—")


def verdict_colours(df: pd.DataFrame, columns=("Prediction", "Correct?")):
    """Colour the verdict text in a table: coral for likely to cancel or wrong, blue for likely to stay.
    Large tables are returned unstyled, because styling every cell would slow the page down."""
    cols = [c for c in columns if c in df.columns]
    if not cols or len(df) > 2000:
        return df
    tone = {"Likely to cancel": "color:#B42D33;font-weight:600", "Wrong": "color:#B42D33;font-weight:600",
            "Likely to stay": "color:#1D4ED8;font-weight:600"}
    return df.style.map(lambda v: tone.get(v, ""), subset=cols)


def step(icon_name: str, title: str):
    st.html(f'<div class="hs-step">{icon(icon_name)}{escape(title)}</div>')


def nav_link(page: str, label: str, icon_name: str | None = None):
    """st.page_link that degrades to plain text when a page runs on its own (as in the tests)."""
    try:
        st.page_link(page, label=label, icon=icon_name)
    except StreamlitAPIException:
        st.caption(label)


def footer():
    st.html('<div class="hs-footer"><span>HotelSight · Hotel Booking Cancellation Prediction</span>'
            '<span>Dataset from Antonio, de Almeida &amp; Nunes (2019)</span></div>')


@st.cache_resource(show_spinner="Loading the saved model (once)…")
def get_model() -> DeployedModel:
    """Loaded once per server process. Nothing is trained here."""
    m = DeployedModel(threads=os.cpu_count() or 2)   # threads only change speed (batch scoring), not results
    _ = m.explainer           # build the TreeSHAP explainer once as well
    return m


@st.cache_data
def get_countries() -> dict:
    return country_names()


@st.cache_data
def get_ranges() -> dict:
    return input_ranges()


@st.cache_data
def load(name: str):
    return getattr(results, name)()


def pct(x: float, digits: int = 1) -> str:
    """Percent text; extra decimals near 0% and 100% so 99.98% never shows as 100.0%."""
    if digits == 1 and (x > 0.995 or x < 0.005):
        digits = 2
    return f"{100 * x:.{digits}f}%"


# ------------------------------------------------------------------ display currency
# The model works in euros, so data, history, exports and the room-rate input stay in EUR. Only amounts shown on
# screen are converted, using the dated rate table in hotelsight/currency.py.
def _fx() -> dict:
    return st.session_state.get("fx") or currency.load_rates()


def currency_code() -> str:
    code = st.session_state.get("currency", currency.BASE)
    return code if code in currency.CURRENCIES else currency.BASE


def euros(x: float) -> str:
    """An amount held in euros, shown in the chosen display currency (the name is kept from the euro-only version)."""
    return currency.fmt(x, currency_code(), _fx())


def money_formatter():
    """euros() with the display currency and rates fixed now, for work done outside the page run (downloads)."""
    code, fx = currency_code(), _fx()
    return lambda x: currency.fmt(x, code, fx)


def money(x: float, digits: int | None = None) -> str:
    """Like euros(), with a fixed number of decimals when digits is given."""
    return currency.fmt(x, currency_code(), _fx(), digits)


@st.cache_data(show_spinner="Loading the booking history…")
def booking_history() -> pd.DataFrame:
    """The cleaned historical bookings for the performance views (read once per session)."""
    from hotelsight import analytics
    return analytics.load_bookings()


def saved_predictions():
    """(raw history with stay values, tidy insight frame) for the saved predictions, or (None, None) when empty."""
    from hotelsight import history, insights
    h = history.load()
    if h.empty:
        return None, None
    h = history.with_stay(h)
    data = insights.prepare(h, get_countries())
    data["reference"], data["batch_id"], data["source"] = h["reference"], h["batch_id"], h["source"]
    data["id"] = h["id"]
    data["batch_name"], data["created_at"] = h["batch_name"], h["created_at"]
    return h, data


ALL_UPLOADS, ALL_YEARS, ALL_WEEKS = "All checks and uploads", "All years", "All weeks"
DATA_HISTORY, DATA_CURRENT = "Booking history dataset", "Current predicted bookings"   # the two performance sources


def prediction_filters(data: pd.DataFrame, key: str):
    """The same filter bar on the risk pages: check or upload, arrival year and arrival week.

    Returns (rows for the chosen upload and year, rows for the chosen week as well, chosen week or ALL_WEEKS).
    Another page can open this one on a given upload by setting st.session_state[f"{key}_batch"] first."""
    batches = (data.groupby("batch_id").agg(name=("batch_name", "first"), when=("created_at", "min"),
                                            n=("reference", "size")).sort_values("when", ascending=False))
    label = {b: f"{r['name']} · {r['when']:%d %b %Y %H:%M} · {r['n']:,} reservation{'s' * (r['n'] != 1)}"
             for b, r in batches.iterrows()}
    options = [ALL_UPLOADS] + list(batches.index)
    if st.session_state.get(f"{key}_batch") not in options:
        st.session_state.pop(f"{key}_batch", None)
    with st.container(key=f"card_{key}_filters"):
        c1, c2, c3 = st.columns([1.7, .8, 1.2])
        pick = c1.selectbox("Check or upload", options, key=f"{key}_batch",
                            format_func=lambda b: b if b == ALL_UPLOADS else label[b])
        from hotelsight.insights import unique_reservations
        # each reservation once (its latest save), as on the Overview and Hotel performance pages
        d = unique_reservations(data if pick == ALL_UPLOADS else data[data["batch_id"] == pick])
        years = sorted(int(y) for y in d["arrival"].dt.year.dropna().unique())
        year = c2.selectbox("Arrival year", [ALL_YEARS] + years, key=f"{key}_year_{pick}")
        if year != ALL_YEARS:
            d = d[d["arrival"].dt.year == year]
        weeks = [pd.Timestamp(w) for w in sorted(d["week"].dropna().unique())]
        week = c3.selectbox("Arrival week", [ALL_WEEKS] + weeks, key=f"{key}_week_{pick}_{year}",
                            format_func=lambda w: w if isinstance(w, str) else f"Week of {w:%d %b %Y}",
                            help="Weeks run Monday to Sunday by arrival date.")
    sel = d if week == ALL_WEEKS else d[d["week"] == week]
    return d, sel, week


def to_display(values_eur):
    """Euro amounts (a number or a Series) converted to the display currency, for charts."""
    return currency.convert(values_eur, currency_code(), _fx())


_EURO_TEXT = re.compile(r"€([\d,]+(?:\.\d+)?)")


def convert_euro_text(text):
    """Convert euro amounts written inside a saved text such as 'Average daily rate (EUR): €95.00' for display.

    In another currency the '(EUR)' unit tag is dropped too, so the label does not contradict the converted amount."""
    code = currency_code()
    if code == currency.BASE or not isinstance(text, str):
        return text
    text = text.replace(" (EUR)", "")
    if "€" not in text:
        return text
    return _EURO_TEXT.sub(lambda m: currency.fmt(float(m.group(1).replace(",", "")), code, _fx(), 2), text)


def money_view(df: pd.DataFrame, columns: list[str]):
    """A display copy of df with the named EUR columns converted and renamed, plus their column_config.

    A column called 'Stay value (EUR)' becomes 'Stay value (MYR)'. The original df is untouched, so exports stay in EUR."""
    code, fx = currency_code(), _fx()
    view, config = df.copy(), {}
    for col in columns:
        new = col.replace("(EUR)", f"({code})")
        view[col] = currency.convert(pd.to_numeric(view[col], errors="coerce"), code, fx)
        view = view.rename(columns={col: new})
        config[new] = st.column_config.NumberColumn(format=currency.column_format(code))
    return view, config


def currency_control():
    """Sidebar: choose the display currency and refresh the exchange rates."""
    if "fx" not in st.session_state:
        st.session_state["fx"] = currency.load_rates()
    with st.sidebar:
        st.selectbox("Show amounts in", list(currency.CURRENCIES), key="currency",
                     format_func=lambda c: f"{c} · {currency.CURRENCIES[c][0]}",
                     help="The model works in euros. The room rate you enter and any downloaded file stay in EUR. "
                          "Only the amounts shown on screen are converted.")
        code, fx = currency_code(), st.session_state["fx"]
        if code != currency.BASE:
            when = pd.Timestamp(fx["date"]).strftime("%d %b %Y")
            st.caption(f"1 EUR = {currency.rate(code, fx):,.4f} {code} · rates of {when}")
            if st.button("Update rates", key="fx_update", icon=":material/sync:", width="stretch",
                         help="Get the latest European Central Bank reference rates. Needs an internet connection."):
                try:
                    st.session_state["fx"] = currency.refresh()
                    st.toast("Exchange rates updated.", icon=":material/check_circle:")
                    st.rerun()
                except Exception:                                    # offline or the service is down: keep the old rates
                    st.toast("Could not reach the rate service. The saved rates are still in use.",
                             icon=":material/warning:")


def friendly(field: str) -> str:
    return FRIENDLY_NAME.get(field, field)


def base_chart(chart: alt.Chart) -> alt.Chart:
    return (chart.configure(font=FONT, background="transparent", padding={"left": 6, "right": 16, "top": 4, "bottom": 4})
                 .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor=PAL["grid"], domainColor=PAL["domain"],
                                 labelFontSize=12, titleFontSize=12, titleFontWeight=500, titlePadding=8, labelLimit=260, tickColor=PAL["domain"])
                 .configure_axisDiscrete(ticks=False, domain=False, labelPadding=8)
                 .configure_view(strokeWidth=0)
                 .configure_title(color=INK, fontSize=14, fontWeight=600, anchor="start")
                 .configure_legend(labelColor=MUTED, titleColor=MUTED, labelFontSize=12, symbolType="circle"))


def show_chart(chart):
    """Draw a finished chart at full width, without Streamlit's chart theme (base_chart sets the look)."""
    st.altair_chart(chart, width="stretch", theme=None)


def diverging_legend(title: str = "", totals: bool = False):
    """Legend for diverging_bars and waterfall_chart, drawn in HTML so long axis labels never push it out of the chart."""
    dot = '<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{};margin-right:6px"></span>'
    score = f'<span>{dot.format(TOTAL)}Score</span>' if totals else ""
    st.html(f'<div style="display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;font-size:13px;color:{MUTED}">'
            f'{f"<span class=hs-card-title style=margin:0;flex:1>{escape(title)}</span>" if title else ""}'
            f'<span>{dot.format(CANCEL)}Raises cancellation risk</span><span>{dot.format(STAY)}Lowers cancellation risk</span>'
            f'{score}</div>')


def waterfall_chart(rows: list[dict], height=None):
    """SHAP waterfall for one booking: from the model's average score to this booking's score.

    Red steps raise the cancellation risk, blue steps lower it, grey bars are the two scores measured from zero.
    Each step starts where the previous one ended, so the bars are read left to right like a running total."""
    df = pd.DataFrame(rows)
    df["Type"] = [("Score" if r["kind"] != wf.STEP else "Raises cancellation risk" if r["value"] > 0
                   else "Lowers cancellation risk") for r in rows]
    signed = lambda v: f"{v:+.2f}".replace("-", "−")
    df["text"] = [(f"{r['value']:+.3f}".replace("-", "−") + f" · {wf.probability(r['score']):.1%}") if r["kind"] != wf.STEP
                  else signed(r["value"]) for r in rows]
    df["tip"] = df[["start", "end"]].max(axis=1)
    df["Contribution (log-odds)"] = [signed(r["value"]) if r["kind"] == wf.STEP else "–" for r in rows]
    df["Score after this step"] = [f"{r['score']:+.3f}".replace("-", "−") for r in rows]
    df["Probability at this point"] = [f"{wf.probability(r['score']):.1%}" for r in rows]
    order = list(df["label"])
    lo, hi = min(0.0, float(df[["start", "end"]].min().min())), max(0.0, float(df["tip"].max()))
    pad = 0.24 * max(hi - lo, 1e-6)                          # room for the value labels
    x = alt.X("start:Q", title="Score (log-odds)", scale=alt.Scale(domain=[lo - (0.04 * (hi - lo)), hi + pad], nice=False))
    bars = alt.Chart(df).mark_bar(cornerRadius=3, height={"band": 0.66}).encode(
        y=alt.Y("label:N", sort=order, title=None), x=x, x2="end:Q",
        color=alt.Color("Type:N", scale=alt.Scale(domain=["Raises cancellation risk", "Lowers cancellation risk", "Score"],
                                                  range=[CANCEL, STAY, TOTAL]), legend=None),
        tooltip=[alt.Tooltip("label:N", title="Input"), "Contribution (log-odds):N", "Score after this step:N",
                 "Probability at this point:N"])
    text = alt.Chart(df).mark_text(align="left", dx=6, color=INK, fontSize=12).encode(
        y=alt.Y("label:N", sort=order), x="tip:Q", text="text:N")
    base = float(df["end"].iloc[0])
    start_line = alt.Chart(pd.DataFrame({"x": [base]})).mark_rule(color=TOTAL, strokeDash=[4, 3]).encode(x="x:Q")
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#8492A6").encode(x="x:Q")
    return base_chart((zero + start_line + bars + text).properties(height=alt.Step(height or 30)))


def diverging_bars(df: pd.DataFrame, label: str, value: str, value_title: str, tooltip: list, height=None):
    """Horizontal bars from 0: red = pushes towards cancellation, blue = away from it."""
    df = df.copy()
    df["Direction"] = df[value].map(lambda v: "Raises cancellation risk" if v > 0 else "Lowers cancellation risk")
    df["text"] = df[value].map(lambda v: f"{v:+.2f}".replace("-", "−"))
    order = list(df[label])
    lo, hi = min(0.0, float(df[value].min())), max(0.0, float(df[value].max()))
    pad = 0.18 * max(hi - lo, 1e-6)                       # room for the value labels on both sides
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=4, height={"band": 0.66}).encode(
        y=alt.Y(f"{label}:N", sort=order, title=None),
        x=alt.X(f"{value}:Q", title=value_title,
                scale=alt.Scale(domain=[lo - (pad if lo < 0 else 0), hi + (pad if hi > 0 else 0)], nice=False)),
        color=alt.Color("Direction:N", scale=alt.Scale(domain=["Raises cancellation risk", "Lowers cancellation risk"],
                                                       range=[CANCEL, STAY]), legend=None),   # HTML legend: see diverging_legend
        tooltip=tooltip)
    text = alt.Chart(df).mark_text(dx=alt.ExprRef("datum['" + value + "'] > 0 ? 6 : -6"),
                                   align=alt.ExprRef("datum['" + value + "'] > 0 ? 'left' : 'right'"),
                                   color=INK, fontSize=12).encode(
        y=alt.Y(f"{label}:N", sort=order), x=f"{value}:Q", text="text:N")
    rule = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#8492A6").encode(x="x:Q")
    return base_chart((bars + text + rule).properties(height=alt.Step(height or 30)))


def sidebar_model_card():
    """The deployed model's name at the bottom of the sidebar."""
    sel = load("selected")
    with st.sidebar:
        st.html(f'<div class="hs-side"><b>{escape(sel["model"])} model</b></div>')
