from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter
import streamlit as st

HERE = Path(__file__).resolve().parent
def find_project_root() -> Path:
    """Resolve the project root from this file, even when launched elsewhere."""
    candidates = [HERE.parent, Path.cwd(), *HERE.parents]
    for candidate in candidates:
        if (candidate / "dataset" / "requests.csv").is_file():
            return candidate.resolve()
    return HERE.parent.resolve()


ROOT = find_project_root()
sys.path.insert(0, str(HERE))
from finance_agent import OrchestratorAgent, run_pipeline, read_csv, as_float

st.set_page_config(page_title="Buy or Wait | FinPilot", page_icon="💸", layout="wide", initial_sidebar_state="expanded")
st.markdown("""
<style>
:root { --ink:#eaf1ff; --muted:#9daec9; --panel:#111d32; --line:#253751; }
.stApp { background: radial-gradient(circle at 10% 0%, #1c3150 0%, #0a1220 44%, #080e19 100%); color:var(--ink); }
[data-testid="stSidebar"] { background:#0d1829; border-right:1px solid #263850; }
.block-container { padding-top:1.5rem; padding-bottom:2.5rem; max-width:1450px; }
.hero { padding:25px 28px; border:1px solid #2c4568; border-radius:22px; background:linear-gradient(115deg,rgba(24,50,82,.95),rgba(21,32,55,.88)); box-shadow:0 16px 45px rgba(0,0,0,.24); margin-bottom:20px; }
.hero-kicker { color:#74d9c1; font-size:12px; letter-spacing:2px; font-weight:800; text-transform:uppercase; }
.hero h1 { color:#f5f8ff; font-size:36px; margin:5px 0 5px; letter-spacing:-1.1px; }
.hero p { color:#b7c7de; margin:0; font-size:15px; }
.metric { border:1px solid #293e5b; border-radius:17px; background:linear-gradient(145deg,#14243a,#101b2d); padding:17px 18px; min-height:110px; }
.metric-label { font-size:12px; color:#91a8c7; text-transform:uppercase; letter-spacing:1px; font-weight:700; }
.metric-value { font-size:29px; color:#f3f7ff; font-weight:800; margin-top:8px; }
.metric-note { font-size:11px; color:#8ca4c4; margin-top:2px; }
.section-title { color:#f1f5fc; font-size:19px; font-weight:750; margin:12px 0 8px; }
.info-card { border:1px solid #2a405e; border-radius:16px; background:#101c2e; padding:16px 18px; margin:8px 0; }
.small-muted { color:#9eb0c9; font-size:12px; }
.status-pill { display:inline-block; border-radius:30px; padding:4px 10px; font-size:11px; font-weight:800; letter-spacing:.3px; background:#263b55; color:#dbe9ff; }
div[data-testid="stDataFrame"] { border:1px solid #283b55; border-radius:14px; overflow:hidden; }
.stButton>button { border-radius:11px; border:1px solid #4a9f9b; background:linear-gradient(90deg,#237c7c,#286a9e); color:white; font-weight:800; padding:.65rem 1rem; }
.stButton>button:hover { border-color:#8be6d2; color:white; }
hr { border-color:#263a54; }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero">
  <div class="hero-kicker">LOCAL-FIRST FINANCIAL INTELLIGENCE</div>
  <h1>💸 FinPilot · Buy or Wait?</h1>
  <p>Personalized affordability decisions built around real cash-flow, upcoming commitments and your minimum-balance rule.</p>
</div>
""", unsafe_allow_html=True)

required = ["requests.csv", "financial_profiles.csv", "financial_events.csv", "exchange_rates.csv", "request_payment_options.csv", "messages.csv", "images.csv"]
missing = [x for x in required if not (ROOT / "dataset" / x).exists()]
if missing:
    st.error("Dataset is incomplete. The project expects the official challenge dataset in the repository's dataset/ folder.")
    st.caption(f"Project root detected: {ROOT}")
    st.code("\n".join(str(ROOT / "dataset" / name) for name in missing))
    st.info("Run START_FINPILOT.bat from the extracted project package. It locates or downloads the public challenge dataset and assembles the repository automatically.")
    st.stop()

with st.sidebar:
    st.markdown("### ⚙️ Workspace")
    st.caption("Runs locally · No API key required")
    st.markdown("---")
    if st.button("▶ Run all predictions", use_container_width=True):
        with st.spinner("Reconstructing financial state and validating plans…"):
            rows, errors = run_pipeline(ROOT)
        if errors:
            st.error(f"Generated output.csv with {len(errors)} validation issue(s). See evaluation_report.md.")
        else:
            st.success(f"Generated and structurally validated {len(rows)} predictions.")
        st.rerun()
    if st.button("🧪 Run sample benchmark", use_container_width=True):
        from finance_agent import evaluate_samples
        result = evaluate_samples(ROOT)
        st.session_state["benchmark"] = result
        st.rerun()
    st.markdown("---")
    st.caption("Pipeline: Evidence → Forecast → Plan → Safety Check → Explanation")

output_path = ROOT / "output.csv"
if not output_path.exists():
    st.info("Your workspace is ready. Click **Run all predictions** in the sidebar to create output.csv.")
    st.stop()

outputs = read_csv(output_path)
requests = read_csv(ROOT / "dataset" / "requests.csv")
profiles = {r["user_id"]: r for r in read_csv(ROOT / "dataset" / "financial_profiles.csv")}
request_map = {r["request_id"]: r for r in requests}
counts = Counter(r.get("affordability_status", "unknown") for r in outputs)
valid = len(outputs) == len(requests)

c1,c2,c3,c4 = st.columns(4)
metrics = [("REQUESTS ANALYZED", str(len(outputs)), "One row per finance request"),
           ("AFFORDABLE NOW", str(counts.get("affordable_now",0)), "Safe to pay in full today"),
           ("WITH A PLAN", str(counts.get("affordable_with_plan",0)), "Partial or installment strategy"),
           ("NEEDS CAUTION", str(counts.get("not_affordable",0)+counts.get("affordable_later",0)), "Wait or do not proceed")]
for col,(label,value,note) in zip([c1,c2,c3,c4],metrics):
    col.markdown(f'<div class="metric"><div class="metric-label">{label}</div><div class="metric-value">{value}</div><div class="metric-note">{note}</div></div>', unsafe_allow_html=True)

st.markdown('<div class="section-title">Decision overview</div>', unsafe_allow_html=True)
left,right = st.columns([1.1,1])
with left:
    st.markdown('<div class="info-card">', unsafe_allow_html=True)
    st.markdown("**Affordability distribution**")
    st.bar_chart({"Requests": {"Affordable now":counts.get("affordable_now",0), "With a plan":counts.get("affordable_with_plan",0), "Later":counts.get("affordable_later",0), "Not affordable":counts.get("not_affordable",0)}})
    st.markdown('</div>', unsafe_allow_html=True)
with right:
    avg_safe = []
    for o in outputs:
        req = request_map.get(o.get("request_id"), {})
        amt = as_float(req.get("requested_amount"), 0.0) or 0.0
        safe = as_float(o.get("amount_safe_to_pay"), 0.0) or 0.0
        if amt > 0:
            avg_safe.append(min(1.0, max(0.0, safe/amt)))
    mean_safe = sum(avg_safe)/len(avg_safe)*100 if avg_safe else 0
    st.markdown('<div class="info-card">', unsafe_allow_html=True)
    st.markdown("**Safety & validation**")
    st.metric("Average request amount safe today", f"{mean_safe:.1f}%")
    st.metric("Output/request row count", f"{len(outputs)} / {len(requests)}", delta="Aligned" if valid else "Mismatch")
    st.caption("This dashboard shows deterministic agent outputs. Hidden-ground-truth accuracy must be judged separately.")
    st.markdown('</div>', unsafe_allow_html=True)

st.markdown('<div class="section-title">Request explorer</div>', unsafe_allow_html=True)
filter1,filter2,filter3 = st.columns([1.5,1,1])
query = filter1.text_input("Search request or user", placeholder="request_26 / user_26")
status_filter = filter2.selectbox("Affordability", ["All"] + sorted(set(r.get("affordability_status","") for r in outputs)))
type_filter = filter3.selectbox("Request type", ["All"] + sorted(set(r.get("request_type","") for r in requests)))
joined = []
for o in outputs:
    q = request_map.get(o.get("request_id"), {})
    p = profiles.get(q.get("user_id", ""), {})
    combined = {**q, **o, "currency":p.get("home_currency","")}
    if query and query.lower() not in (combined.get("request_id","")+" "+combined.get("user_id","")).lower():
        continue
    if status_filter != "All" and o.get("affordability_status") != status_filter:
        continue
    if type_filter != "All" and q.get("request_type") != type_filter:
        continue
    joined.append(combined)
if joined:
    display = [{"Request":r.get("request_id"), "User":r.get("user_id"), "Type":r.get("request_type"),
               "Requested":f"{r.get('requested_amount')} {r.get('currency')}",
               "Safe today":f"{r.get('amount_safe_to_pay')} {r.get('currency')}",
               "Status":r.get("affordability_status"), "Method":r.get("recommended_payment_method")} for r in joined]
    st.dataframe(display, use_container_width=True, hide_index=True)
    selected_id = st.selectbox("Open a decision", [r["request_id"] for r in joined])
    selected = next(r for r in joined if r["request_id"] == selected_id)
    st.markdown('<div class="info-card">', unsafe_allow_html=True)
    st.markdown(f"**{selected_id} · {selected.get('request_type','').replace('_',' ').title()}**")
    st.markdown(f"<span class='status-pill'>{selected.get('affordability_status','').upper()}</span>", unsafe_allow_html=True)
    st.write(selected.get("request_text", ""))
    a,b,c = st.columns(3)
    a.metric("Safe today", f"{selected.get('amount_safe_to_pay')} {selected.get('currency')}")
    b.metric("Payment method", selected.get("recommended_payment_method"))
    b.caption("Recommended path")
    c.metric("Earliest full payment", selected.get("earliest_date_for_full_payment") or "Not within 90 days")
    st.markdown("**Payment plan**")
    st.code(selected.get("payment_plan", "none"), language="text")
    st.markdown("**Spending changes**")
    st.write(selected.get("spending_changes_needed", "none"))
    st.markdown("**Why FinPilot decided this**")
    st.write(selected.get("decision_explanation", ""))
    st.markdown('</div>', unsafe_allow_html=True)
else:
    st.info("No requests match your filters.")

st.markdown('<div class="section-title">Agent design</div>', unsafe_allow_html=True)
st.markdown("""
<div class="info-card">
  <b>01 · Evidence agent</b><br><span class="small-muted">Joins profile, event, message and image evidence; applies direct cancellations or amendments; uses optional local OCR for blank amounts.</span><br><br>
  <b>02 · Forecast agent</b><br><span class="small-muted">Reconstructs recurring cash flows and confirmed future credits, converts using the supplied dated FX table, and projects the next 90 days.</span><br><br>
  <b>03 · Planner agent</b><br><span class="small-muted">Compares full payment, partial payment, and supplied installment schedules against user preferences and deadlines.</span><br><br>
  <b>04 · Safety verifier</b><br><span class="small-muted">Simulates every day and keeps the balance above the user's minimum after every debit and proposed payment.</span><br><br>
  <b>05 · Explanation agent</b><br><span class="small-muted">Produces a brief, auditable rationale from the actual forecast and chosen plan.</span>
</div>
""", unsafe_allow_html=True)

with st.expander("📦 Submission files & evaluation"):
    st.write("Root output: `output.csv` · Submission archive: `code.zip` · Evaluation: `code/evaluation/`")
    report = ROOT / "code" / "evaluation" / "evaluation_report.md"
    if report.exists():
        st.text(report.read_text(encoding="utf-8"))
    if "benchmark" in st.session_state:
        st.json(st.session_state["benchmark"])
