import os
import json
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError
from schemas import ExtractionResponse, ExtractedClaim, VerificationVerdict
from tools import check_domain_reputation, search_fact_check_web

load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.8-flash"

def generate_with_fallback(contents: str, config: types.GenerateContentConfig):
    try:
        return client.models.generate_content(
            model=PRIMARY_MODEL,
            contents=contents,
            config=config,
        )
    except ServerError:
        return client.models.generate_content(
            model=FALLBACK_MODEL,
            contents=contents,
            config=config,
        )

def extract_claims(raw_post: str) -> list[ExtractedClaim]:
    prompt = f"""
    Analyze the following post and extract ONLY verifiable factual claims.
    Ignore pure personal opinions or jokes without factual assertions.
    Rate virality_potential (1-10) and harm_severity (1-10) objectively.

    Post:
    {raw_post}
    """
    response = generate_with_fallback(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ExtractionResponse,
        ),
    )
    parsed = ExtractionResponse.model_validate_json(response.text)
    return parsed.claims

def verify_and_score_claim(claim: ExtractedClaim) -> VerificationVerdict:
    # Step 1: Use Chat session for clean Automatic Function Calling (capped to 1-2 tool calls)
    research_prompt = f"""
    Verify this claim using the provided tools.
    Claim: "{claim.claim_text}"
    Source URL: {claim.source_url or "None provided"}

    Instructions:
    - Call search_fact_check_web ONCE with a concise query.
    - Call check_domain_reputation ONLY if a Source URL is provided.
    - Then immediately summarize what the evidence shows.
    """
    chat_config = types.GenerateContentConfig(
        tools=[check_domain_reputation, search_fact_check_web],
    )
    try:
        chat = client.chats.create(model=PRIMARY_MODEL, config=chat_config)
        research_response = chat.send_message(research_prompt)
    except ServerError:
        chat = client.chats.create(model=FALLBACK_MODEL, config=chat_config)
        research_response = chat.send_message(research_prompt)

    # Step 2: Convert findings into a strict VerificationVerdict schema
    verdict_prompt = f"""
    Based strictly on the research findings below, classify the claim status as VERIFIED, DEBUNKED, or UNVERIFIED.

    Claim: "{claim.claim_text}"
    Research Findings:
    {research_response.text}
    """
    verdict_response = generate_with_fallback(
        contents=verdict_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=VerificationVerdict,
        ),
    )
    verdict = VerificationVerdict.model_validate_json(verdict_response.text)

    # Stage 4: Risk-Ranked Triage Scoring
    status_multiplier = 1.5 if verdict.status == "DEBUNKED" else (1.2 if verdict.status == "UNVERIFIED" else 0.2)
    verdict.triage_priority_score = round(claim.harm_severity * claim.virality_potential * status_multiplier, 2)
    return verdict

def run_triage_pipeline(posts: list[str]) -> list[dict]:
    all_verdicts: list[VerificationVerdict] = []
    for post in posts:
        claims = extract_claims(post)
        for claim in claims:
            verdict = verify_and_score_claim(claim)
            all_verdicts.append(verdict)

    ranked_queue = sorted(all_verdicts, key=lambda v: v.triage_priority_score, reverse=True)
    return [v.model_dump() for v in ranked_queue]

if __name__ == "__main__":
    sample_feed = [
        "Filter coffee in Chennai is honestly the best way to wake up!",
        "BREAKING: Drinking boiled neem water cures dengue fever within 6 hours, doctors hiding this! Share fast!",
        "ISRO successfully launched the Aditya-L1 solar mission to study the Sun from Lagrange Point 1. Source: https://isro.gov.in"
    ]

    print("Running SieveItOut Autonomous Triage Pipeline...\n")
    triage_queue = run_triage_pipeline(sample_feed)
    print(json.dumps(triage_queue, indent=2))