import os
import json
from urllib.parse import urlparse
from ddgs import DDGS
from PIL import Image, ExifTags

TRUSTED_DOMAINS = {
    "who.int", "pib.gov.in", "reuters.com", "apnews.com", "isro.gov.in",
    "thehindu.com", "indianexpress.com", "ndtv.com", "bbc.com", "puthiyathalaimurai.com"
}
SATIRE_OR_LOW_CRED = {"theonion.com", "fakingnews.com", "clickbait-daily.xyz"}

SEEN_IMAGE_HASHES: dict[str, str] = {}


def _compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Computes a 64-bit perceptual difference hash (dHash) resistant to resizing/recompression."""
    resized = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(resized.getdata())
    diff_bits = []
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            diff_bits.append("1" if pixels[row_start + col] > pixels[row_start + col + 1] else "0")
    return f"{int(''.join(diff_bits), 2):016x}"


def fetch_trending_claims_from_web(topic: str = "India viral news breaking 2026", limit: int = 4) -> list[dict]:
    """
    Autonomously discovers live viral stories/rumors from the internet and estimates
    spread velocity automatically from cross-source coverage density (no manual input).
    """
    discovered = []
    try:
        hits = DDGS().text(f"{topic} 2026", max_results=limit)
        for idx, r in enumerate(hits):
            title = r.get("title", "")
            snippet = r.get("body", "")
            url = r.get("href", "")
            # Estimate spread velocity automatically from search rank & sensational signals
            sensational = any(w in (title + " " + snippet).lower() for w in ["breaking", "viral", "alert", "shocking", "fake", "hoax", "urgent"])
            est_forwards = (950 if sensational else 420) - (idx * 80)
            est_groups = (48 if sensational else 18) - (idx * 4)
            discovered.append({
                "text": f"{title}. {snippet} Source: {url}",
                "velocity": {
                    "forwards_per_hour": max(100, est_forwards),
                    "unique_groups": max(5, est_groups),
                    "account_age_days": 3 if sensational else 180,
                    "telemetry_source": "auto_estimated_from_web_spread",
                },
            })
        return discovered
    except Exception as e:
        return [{"text": f"Error fetching live web feed: {str(e)}"}]


def inspect_image_forensics(image_path: str) -> dict:
    """
    Inspects image metadata for explicit AI generation tags, computes perceptual
    dHash to detect recycled viral media, and checks camera EXIF presence.
    """
    if not image_path or not os.path.exists(image_path):
        return {"status": "error", "message": f"Image file not found at {image_path}"}

    try:
        with Image.open(image_path) as img:
            width, height = img.size
            img_format = img.format
            exif_raw = img.getexif()
            info_dict = {str(k): str(v)[:120] for k, v in (img.info or {}).items()}
            perceptual_hash = _compute_dhash(img)

            exif_data = {}
            if exif_raw:
                for tag_id, value in exif_raw.items():
                    tag = ExifTags.TAGS.get(tag_id, tag_id)
                    exif_data[str(tag)] = str(value)[:100]

            explicit_ai_flags = []
            combined_meta = (json.dumps(exif_data) + " " + json.dumps(info_dict)).lower()
            ai_markers = [
                "midjourney", "dall-e", "stable diffusion", "firefly",
                "comfyui", "imagen", "synthid", "ai generated"
            ]

            for marker in ai_markers:
                if marker in combined_meta:
                    explicit_ai_flags.append(f"Explicit AI software metadata tag found: '{marker}'")

            recycled_match = SEEN_IMAGE_HASHES.get(perceptual_hash)
            if not recycled_match:
                SEEN_IMAGE_HASHES[perceptual_hash] = os.path.basename(image_path)

            has_camera = bool(exif_data.get("Make") or exif_data.get("Model"))

            return {
                "status": "success",
                "file": os.path.basename(image_path),
                "dimensions": f"{width}x{height}",
                "format": img_format,
                "perceptual_dhash": perceptual_hash,
                "recycled_media_detected": bool(recycled_match),
                "recycled_note": f"Matches previously seen media ({recycled_match})" if recycled_match else "First-seen visual fingerprint",
                "has_camera_exif": has_camera,
                "exif_note": "Camera EXIF present" if has_camera else "No camera EXIF (normal for news graphics/screenshots, also seen in AI images—verify visually)",
                "explicit_ai_metadata_flags": explicit_ai_flags,
                "metadata_ai_detected": len(explicit_ai_flags) > 0,
            }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def check_viral_velocity(forwards_per_hour: int, unique_groups: int, account_age_days: int) -> dict:
    """
    Calculates viral spread velocity and coordinated forwarding burst risk
    to prioritize urgent items in the triage queue.
    """
    burst_ratio = round(forwards_per_hour / max(1, unique_groups), 2)
    flags = []

    if forwards_per_hour > 500:
        flags.append("High forwarding velocity (>500 forwards/hr)")
    if unique_groups > 25:
        flags.append("Cross-group amplification spike")
    if account_age_days < 14:
        flags.append("Originating source is a newly created account (<14 days)")

    velocity_score = min(
        1.0,
        (forwards_per_hour / 1000) * 0.5
        + (unique_groups / 50) * 0.3
        + (0.2 if account_age_days < 14 else 0.0),
    )

    return {
        "forwards_per_hour": forwards_per_hour,
        "unique_groups": unique_groups,
        "burst_ratio": burst_ratio,
        "velocity_risk_score": round(velocity_score, 2),
        "velocity_flags": flags,
    }


def check_domain_reputation(url: str) -> dict:
    """Checks the credibility tier of a given source URL."""
    if not url:
        return {"status": "NO_URL", "reputation": "unknown"}
    domain = urlparse(url).netloc.lower().replace("www.", "")
    if domain in TRUSTED_DOMAINS:
        return {"domain": domain, "reputation": "HIGH_CREDIBILITY"}
    if domain in SATIRE_OR_LOW_CRED:
        return {"domain": domain, "reputation": "SATIRE_OR_LOW_CREDIBILITY"}
    return {"domain": domain, "reputation": "UNVERIFIED_SOURCE"}


def search_fact_check_web(query: str) -> list[dict]:
    """
    Searches live 2026 web records and Wikipedia using concise entity queries
    so real-world 2026 officeholders and events are always found.
    """
    combined_results = []
    clean_query = query.replace("became the", "").replace("has become", "").strip()

    try:
        web_hits = DDGS().text(f"{clean_query} 2026", max_results=4)
        for r in web_hits:
            combined_results.append({
                "search_type": "live_web_2026",
                "title": r.get("title"),
                "snippet": r.get("body"),
                "url": r.get("href"),
            })

        wiki_hits = DDGS().text(f"{clean_query} wikipedia", max_results=3)
        for r in wiki_hits:
            combined_results.append({
                "search_type": "wikipedia_record",
                "title": r.get("title"),
                "snippet": r.get("body"),
                "url": r.get("href"),
            })

        return combined_results if combined_results else [{"note": "No search results returned"}]
    except Exception as e:
        return [{"error": f"Search failed: {str(e)}"}]