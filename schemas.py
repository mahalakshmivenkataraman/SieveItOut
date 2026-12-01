from typing import Literal, List
from pydantic import BaseModel, Field

class ExtractedClaim(BaseModel):
    claim_text: str = Field(description="A single, standalone verifiable factual claim.")
    category: Literal["health", "finance", "civic", "general"]
    virality_potential: int = Field(ge=1, le=10, description="1=low, 10=highly viral")
    harm_severity: int = Field(ge=1, le=10, description="1=harmless, 10=severe real-world harm")
    source_url: str | None = Field(default=None, description="URL mentioned in the post, if any.")

class ExtractionResponse(BaseModel):
    claims: List[ExtractedClaim]

class VerificationVerdict(BaseModel):
    claim_text: str
    status: Literal["VERIFIED", "DEBUNKED", "UNVERIFIED"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_summary: str = Field(description="Concise explanation grounded in tool outputs.")
    triage_priority_score: float = Field(default=0.0, description="Computed risk score for reviewer queue.")