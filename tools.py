from urllib.parse import urlparse
from ddgs import DDGS

TRUSTED_DOMAINS = {"who.int", "pib.gov.in", "reuters.com", "apnews.com", "isro.gov.in"}
SATIRE_OR_LOW_CRED = {"theonion.com", "fakingnews.com", "clickbait-daily.xyz"}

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
    """Searches live web snippets to verify or debunk a factual claim."""
    try:
        results = DDGS().text(f"{query} fact check", max_results=3)
        return [{"title": r.get("title"), "snippet": r.get("body"), "url": r.get("href")} for r in results]
    except Exception as e:
        return [{"error": f"Search failed: {str(e)}"}]