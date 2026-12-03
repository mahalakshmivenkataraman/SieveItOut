# 🛡️ SieveItOut — Autonomous Multi-Modal Verification & Triage Agent

> **Shaastra 2027 (IIT Madras) • CyberPeace Foundation ISR Innovation Hackathon**  
> **Track:** Problem Statement 01 — Agentic AI Tools (Defence Intelligence Summit 2027)  
> **Submitted by:** Mahalakshmi Venkataraman (B.E. CSE, SSN College of Engineering, Chennai)

---

## 📌 Overview
**SieveItOut** is an autonomous multi-modal verification and triage agent built to **spot, check, classify, and prioritize** synthetic media and viral misinformation before irreversible public or financial harm occurs.

Unlike single-file detectors that output an unexplained probability score after users file a complaint, SieveItOut:
1. **Filters out harmless chatter** (casual opinions/jokes) so reviewers experience zero alert fatigue.
2. **Chains verification tools automatically** based on payload type (text, URL, image, viral spread telemetry).
3. **Classifies every verifiable claim into 4 clear categories:**
   - `VERIFIED` — Confirmed true by live news/records with authentic media (auto-cleared, no takedown).
   - `DEBUNKED` — Proven false by live fact-checks or official records.
   - `UNVERIFIED` — Breaking rumor lacking sufficient confirmation yet (routed to human review).
   - `MANIPULATED_MEDIA` — AI-generated image, doctored visual, or recycled photo used to fabricate a breaking event.
4. **Prioritizes urgent threats** using a risk score (`Harm Severity × Viral Spread × Label Weight × Burst Boost`) and logs every human moderator decision with a **SHA-256 tamper-evident audit hash**.

---

## ⚠️ Prototype Scope Disclosure
This repository is an **early Round 1 Proof-of-Concept** built in Python + Gemini API + Streamlit to validate end-to-end agentic tool chaining and human-in-the-loop triage.  
**Planned Finale (Round 2) Upgrades:**
- Frame-by-frame video deepfake detection (`OpenCV`) and audio spectral/lip-sync mismatch checks.
- Persistent `dHash` database (`SQLite`) pre-indexed with historical crisis imagery.
- Real-time background stream connector for the official organizer sandbox feed.

---

## 🏗️ Project Architecture

```text
SieveItOut/
├── schemas.py        # Strict Pydantic data contracts (ExtractedClaim, VerificationVerdict)
├── tools.py          # Forensic & discovery tools (EXIF + dHash, 2026 live search, domain trust, viral velocity)
├── orchestrator.py   # Autonomous Gemini tool-routing loop, multimodal pixel inspection & risk scoring
├── app.py            # Interactive Streamlit reviewer triage console with SHA-256 audit export
├── requirements.txt  # Python dependencies
└── .gitignore        # Excludes .env API keys and virtual environment
