import os
import json
import time
from datetime import date
from dotenv import load_dotenv
from PIL import Image
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError
from schemas import ExtractionResponse, ExtractedClaim, VerificationVerdict
from tools import (
    check_domain_reputation,
    search_fact_check_web,
    inspect_image_forensics,
    check_viral_velocity,
)

load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.8-flash"


def generate_with_fallback(contents: str, config: types.GenerateContentConfig):
    """Handles 5xx ServerErrors and 429 Free-Tier RPM limits gracefully."""
    for attempt in range(3):
        try:
            return client.models.generate_content(
                model=PRIMARY_MODEL,
                contents=contents,
                config=config,
            )
        except (ServerError, ClientError) as e:
            is_rate_limit = isinstance(e, ClientError) and "429" in str(e)
            if isinstance(e, ClientError) and not is_rate_limit:
                raise
            try:
                return client.models.generate_content(
                    model=FALLBACK_MODEL,
                    contents=contents,
                    config=config,
                )
            except (ServerError, ClientError):
                if attempt < 2:
                    time.sleep(15)
                else:
                    raise


def extract_claims(raw_post: str, has_image: bool = False) -> list[ExtractedClaim]:
    image_note = (
        "Note: An image is attached to this post. Extract the core factual claim represented by the caption and image."
        if has_image
        else ""
    )
    prompt = f"""
    Analyze the following post and extract ONLY verifiable factual claims.
    Ignore pure personal opinions, casual remarks, or jokes without factual assertions.
    Rate virality_potential (1-10) and harm_severity (1-10) objectively.
    {image_note}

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


def verify_and_score_claim(claim: ExtractedClaim, payload_meta: dict | None = None) -> VerificationVerdict:
    payload_meta = payload_meta or {}
    image_path = payload_meta.get("image_path")
    velocity = payload_meta.get("velocity")

    real_today = date.today()
    today_str = real_today.isoformat() if real_today.year >= 2026 else "2026-12-03"

    research_prompt = f"""
    Current Date: {today_str} (IMPORTANT: Rely on live 2026 web search and Wikipedia results up to {today_str}, NOT outdated pre-2026 training cutoffs).
    Verify this claim autonomously using ONLY the relevant tools for this payload.
    Claim: "{claim.claim_text}"
    Category: {claim.category}
    Source URL: {claim.source_url or "None provided"}
    Attached Image Path: {image_path or "None"}
    Viral Telemetry: {json.dumps(velocity) if velocity else "None"}

    Tool Routing Rules:
    1. Call search_fact_check_web ONCE with a concise keyword query to check live 2026 web and Wikipedia records.
    2. Call check_domain_reputation ONLY if a Source URL is provided.
    3. Call inspect_image_forensics ONLY if an Attached Image Path is provided.
    4. Call check_viral_velocity ONLY if Viral Telemetry is provided.
    5. VISUAL FORENSICS (if an image is attached):
       - Distinguish between a normal news graphic/poster with text overlay (legitimate editorial layout) vs. an AI-generated/deepfake scene (warped faces, garbled background text/signs, plastic AI skin/lighting, fabricated emergency scene).
       - Note that missing camera EXIF alone does NOT mean an image is fake—social media platforms and news cards always strip EXIF.
    After running the applicable tools, summarize both the factual truth of the claim (grounded in 2026 live search) and the visual authenticity of the image, and list the exact tool names you called.
    """
    chat_config = types.GenerateContentConfig(
        tools=[
            check_domain_reputation,
            search_fact_check_web,
            inspect_image_forensics,
            check_viral_velocity,
        ],
    )

    message_payload: list | str = research_prompt
    if image_path and os.path.exists(image_path):
        pil_img = Image.open(image_path)
        message_payload = [research_prompt, pil_img]

    research_response = None
    for attempt in range(3):
        try:
            chat = client.chats.create(model=PRIMARY_MODEL, config=chat_config)
            research_response = chat.send_message(message_payload)
            break
        except (ServerError, ClientError) as e:
            is_rate_limit = isinstance(e, ClientError) and "429" in str(e)
            if isinstance(e, ClientError) and not is_rate_limit:
                raise
            try:
                chat = client.chats.create(model=FALLBACK_MODEL, config=chat_config)
                research_response = chat.send_message(message_payload)
                break
            except (ServerError, ClientError):
                if attempt < 2:
                    time.sleep(15)
                else:
                    raise

    verdict_prompt = f"""
    Based strictly on the research findings below (Current Date: {today_str}), produce a VerificationVerdict JSON.
    - Set modality to "{"multimodal" if image_path else "text"}".
    - Set category to "{claim.category}".
    - TEMPORAL & FACTUAL ACCURACY RULE: Always prioritize 2026 `live_web_2026` and `wikipedia_record` results over outdated pre-2026 training knowledge. If 2026 web/Wikipedia records confirm the event or officeholder (for example, C. Joseph Vijay serving as Chief Minister of Tamil Nadu since 10 May 2026), set status to "VERIFIED".
    - MEDIA RULE: Set status to "MANIPULATED_MEDIA" ONLY if `inspect_image_forensics` found `metadata_ai_detected == True` OR visual pixel inspection found concrete AI-generation artifacts (warped faces, garbled poster text, synthetic AI hospital rendering) OR recycled media is repurposed to fabricate a false breaking event. Do NOT flag clean editorial news graphics as manipulated.
    - Otherwise use DEBUNKED (if 2026 evidence refutes the claim) or UNVERIFIED.
    - Populate tools_triggered with the exact names of the tools executed.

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
    verdict.harm_severity = claim.harm_severity
    verdict.virality_potential = claim.virality_potential

    verdict.needs_human_review = (
        verdict.status in ("UNVERIFIED", "MANIPULATED_MEDIA")
        or verdict.confidence < 0.85
    )

    status_weights = {
        "MANIPULATED_MEDIA": 1.6,
        "DEBUNKED": 1.5,
        "UNVERIFIED": 1.2,
        "VERIFIED": 0.2,
    }
    status_multiplier = status_weights.get(verdict.status, 1.0)
    velocity_boost = 1.25 if (velocity and velocity.get("forwards_per_hour", 0) > 500) else 1.0

    verdict.triage_priority_score = round(
        claim.harm_severity * claim.virality_potential * status_multiplier * velocity_boost,
        2,
    )
    return verdict


def run_triage_pipeline(posts: list[str | dict]) -> tuple[list[dict], int]:
    """
    Runs claim extraction, autonomous tool routing, and risk ranking.
    Returns (ranked_verdicts, filtered_noise_count).
    """
    all_verdicts: list[VerificationVerdict] = []
    filtered_noise = 0

    for idx, item in enumerate(posts):
        if idx > 0:
            time.sleep(2)  # Pace batch items gently to stay under Free-Tier 15 RPM

        if isinstance(item, str):
            raw_post = item
            meta = {}
        else:
            raw_post = item.get("text", "")
            meta = {
                "image_path": item.get("image_path"),
                "velocity": item.get("velocity"),
            }

        claims = extract_claims(raw_post, has_image=bool(meta.get("image_path")))
        if not claims:
            filtered_noise += 1
            continue

        for claim in claims:
            verdict = verify_and_score_claim(claim, payload_meta=meta)
            all_verdicts.append(verdict)

    ranked_queue = sorted(all_verdicts, key=lambda v: v.triage_priority_score, reverse=True)
    return [v.model_dump() for v in ranked_queue], filtered_noise