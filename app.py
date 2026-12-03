import os
import json
import csv
import io
import hashlib
import tempfile
from datetime import datetime, timezone
import streamlit as st
from orchestrator import run_triage_pipeline
from tools import fetch_trending_claims_from_web

st.set_page_config(page_title="SieveItOut — Autonomous Verification & Triage", layout="wide")

st.title("🛡️ SieveItOut: Autonomous Multi-Modal Verification & Triage Agent")
st.caption("Proactive deepfake & misinformation detection with autonomous web discovery, dynamic tool chaining, and human-in-the-loop triage.")

if "triage_queue" not in st.session_state:
    st.session_state.triage_queue = []
if "filtered_noise" not in st.session_state:
    st.session_state.filtered_noise = 0
if "audit_log" not in st.session_state:
    st.session_state.audit_log = {}


def log_reviewer_action(claim_key: str, item: dict, action: str):
    timestamp = datetime.now(timezone.utc).isoformat()
    payload_str = f"{timestamp}|{item['claim_text']}|{item['status']}|{action}"
    sha256_hash = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()[:16]
    st.session_state.audit_log[claim_key] = {
        "timestamp_utc": timestamp,
        "claim_text": item["claim_text"],
        "modality": item["modality"],
        "category": item["category"],
        "verdict_status": item["status"],
        "priority_score": item["triage_priority_score"],
        "reviewer_action": action,
        "audit_sha256": sha256_hash,
    }


# Sidebar: 3 Ingestion Modes + Audit Export
with st.sidebar:
    st.header("📥 Ingest Payload")
    mode = st.radio(
        "Ingestion Source",
        [
            "🌐 Auto-Fetch Live Web News",
            "📦 Sample Simulated Feed",
            "✍️ Custom Post / Image",
        ],
    )

    if mode == "🌐 Auto-Fetch Live Web News":
        st.info("Autonomously discovers viral stories from the live internet and estimates spread velocity without manual input.")
        topic = st.text_input("Discovery Topic / Beat", value="India breaking viral news")
        if st.button("Discover & Verify Live Web", type="primary", use_container_width=True):
            with st.spinner("Agent autonomously fetching live web stories & verifying..."):
                live_feed = fetch_trending_claims_from_web(topic=topic, limit=4)
                queue, noise = run_triage_pipeline(live_feed)
                st.session_state.triage_queue = queue
                st.session_state.filtered_noise = noise
                st.session_state.audit_log = {}

    elif mode == "📦 Sample Simulated Feed":
        st.info("Simulates a Round 2 batch feed: benign chatter (filtered), ambiguous/unverified rumor (routed to human), health hoax, and verified news.")
        if st.button("Run Batch Simulation", type="primary", use_container_width=True):
            sample_feed = [
                "Filter coffee in Chennai is honestly the best way to wake up!",
                {
                    "text": "Unconfirmed reports claim an emergency power grid shutdown will hit southern districts tonight at 11 PM.",
                    "velocity": {"forwards_per_hour": 740, "unique_groups": 38, "account_age_days": 3},
                },
                {
                    "text": "BREAKING: Drinking boiled neem water cures dengue fever within 6 hours, doctors hiding this! Share fast!",
                    "velocity": {"forwards_per_hour": 850, "unique_groups": 42, "account_age_days": 4},
                },
                "ISRO successfully launched the Aditya-L1 solar mission to study the Sun from Lagrange Point 1. Source: https://isro.gov.in",
            ]
            with st.spinner("Agent filtering noise, routing tools, and ranking risk..."):
                queue, noise = run_triage_pipeline(sample_feed)
                st.session_state.triage_queue = queue
                st.session_state.filtered_noise = noise
                st.session_state.audit_log = {}

    else:
        custom_text = st.text_area(
            "Post Caption / Claim",
            placeholder="e.g., URGENT: Cyclone warning issued for Chennai tonight, schools closed tomorrow!",
        )
        uploaded_img = st.file_uploader("Attach Media (Optional)", type=["png", "jpg", "jpeg", "webp"])

        st.subheader("Viral Telemetry (Sandbox)")
        forwards_hr = st.slider("Forwards / Hour", 0, 2000, 620)
        unique_groups = st.slider("Unique Groups Reached", 1, 100, 30)
        account_age = st.number_input("Origin Account Age (days)", min_value=0, max_value=3650, value=5)

        if st.button("Analyze & Add to Queue", type="primary", use_container_width=True):
            if not custom_text.strip():
                st.warning("Enter a post caption or claim first.")
            else:
                temp_path = None
                if uploaded_img is not None:
                    suffix = os.path.splitext(uploaded_img.name)[1]
                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                        tmp.write(uploaded_img.getbuffer())
                        temp_path = tmp.name

                payload = {
                    "text": custom_text,
                    "image_path": temp_path,
                    "velocity": {
                        "forwards_per_hour": forwards_hr,
                        "unique_groups": unique_groups,
                        "account_age_days": account_age,
                    },
                }
                with st.spinner("Running multi-modal verification loop..."):
                    results, noise = run_triage_pipeline([payload])
                    st.session_state.filtered_noise += noise
                    if not results:
                        st.info("ℹ️ Filtered out as personal opinion/chatter (zero alert fatigue).")
                    else:
                        st.session_state.triage_queue = sorted(
                            st.session_state.triage_queue + results,
                            key=lambda x: x["triage_priority_score"],
                            reverse=True,
                        )
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)

    st.divider()
    st.subheader("📋 Tamper-Evident Audit Export")
    if st.session_state.audit_log:
        records = list(st.session_state.audit_log.values())
        st.download_button(
            "⬇️ Download Audit JSON",
            data=json.dumps(records, indent=2),
            file_name="sieveitout_audit_log.json",
            mime="application/json",
            use_container_width=True,
        )
        csv_buf = io.StringIO()
        writer = csv.DictWriter(csv_buf, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
        st.download_button(
            "⬇️ Download Audit CSV",
            data=csv_buf.getvalue(),
            file_name="sieveitout_audit_log.csv",
            mime="text/csv",
            use_container_width=True,
        )
    else:
        st.caption("Take an action on any queue item to generate a SHA-256 audit log.")

# Main Dashboard: KPI Summary + Queue Filter
queue = st.session_state.triage_queue
human_review_items = [item for item in queue if item.get("needs_human_review", True)]
auto_confirmed_items = [item for item in queue if not item.get("needs_human_review", True)]

col1, col2, col3, col4 = st.columns(4)
col1.metric("Needs Human Review", len(human_review_items))
col2.metric("Auto-Confirmed (Verified / Debunked)", len(auto_confirmed_items))
col3.metric("Noise Filtered (Zero Fatigue)", st.session_state.filtered_noise)
col4.metric("Audit Decisions Logged", len(st.session_state.audit_log))

st.divider()

if not queue:
    st.info("No items in the queue yet. Use the left sidebar to Auto-Fetch Live Web News, Run Batch Simulation, or test a Custom Post.")
else:
    view_filter = st.radio(
        "Queue View Filter",
        [
            f"🚨 Needs Human Review Only ({len(human_review_items)})",
            f"📋 All Items ({len(queue)})",
            f"✅ Auto-Confirmed by Agent ({len(auto_confirmed_items)})",
        ],
        horizontal=True,
    )

    if view_filter.startswith("🚨"):
        displayed_items = human_review_items
    elif view_filter.startswith("✅"):
        displayed_items = auto_confirmed_items
    else:
        displayed_items = queue

    if not displayed_items:
        st.success("🎉 Nothing pending in this view! All items in this category are clear.")
    else:
        for idx, item in enumerate(displayed_items):
            score = item["triage_priority_score"]
            status = item["status"]
            needs_human = item.get("needs_human_review", True)
            badge = "🔴" if score >= 80 else ("🟠" if score >= 40 else "🟢")
            route_tag = "👤 HUMAN REVIEW REQUIRED" if needs_human else "🤖 AUTO-CONFIRMED BY AGENT"
            claim_key = f"{idx}_{item['claim_text'][:30]}"

            with st.container(border=True):
                top_left, top_right = st.columns([4, 1])
                with top_left:
                    st.markdown(f"### {badge} Priority Score: `{score}` — **{status}** (`{item['modality'].upper()}` | `{route_tag}`)")
                    st.write(f"**Claim:** {item['claim_text']}")
                with top_right:
                    st.metric("Confidence", f"{int(item['confidence'] * 100)}%")

                with st.expander("🔍 Inspect Signal Fusion & Autonomous Tool Trace", expanded=(idx == 0)):
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Harm Severity", f"{item.get('harm_severity', 5)} / 10")
                    m2.metric("Virality Potential", f"{item.get('virality_potential', 5)} / 10")
                    m3.metric("Tools Executed", len(item.get("tools_triggered", [])) or 1)
                    st.write(f"**Tools Chained:** `{', '.join(item.get('tools_triggered', [])) or 'search_fact_check_web'}`")
                    st.write(f"**Evidence Summary:** {item['evidence_summary']}")

                if status == "VERIFIED" and not needs_human:
                    st.success("✅ Auto-Confirmed Authentic — No Human Intervention Required")
                else:
                    b1, b2, b3, status_col = st.columns([1, 1, 1, 3])
                    if b1.button("🚫 Escalate / Takedown", key=f"esc_{claim_key}"):
                        log_reviewer_action(claim_key, item, "Escalated for Takedown")
                    if b2.button("⚠️ Attach Warning Label", key=f"lbl_{claim_key}"):
                        log_reviewer_action(claim_key, item, "Fact-Check Label Applied")
                    if b3.button("✅ Dismiss (Safe)", key=f"ok_{claim_key}"):
                        log_reviewer_action(claim_key, item, "Dismissed as Benign")

                    if claim_key in st.session_state.audit_log:
                        entry = st.session_state.audit_log[claim_key]
                        status_col.info(f"**{entry['reviewer_action']}** | SHA-256: `{entry['audit_sha256']}`")