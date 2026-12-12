"""Central configuration. Every knob is an env var (see .env.example)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelTier(BaseModel):
    """One rung of the cost cascade. All providers speak the OpenAI chat API."""

    name: str
    base_url: str
    model: str
    api_key: str = "not-needed"
    # USD per 1M tokens. 0 for self-hosted; then gpu_cost_per_hour is used instead.
    price_in: float = 0.0
    price_out: float = 0.0
    gpu_cost_per_hour: float = 0.0
    # json_schema = strict structured output (vLLM, OpenAI, OpenRouter, Ollama>=0.5)
    # json_object = "valid JSON" mode only, schema enforced by Pydantic + retry
    structured: str = "json_schema"
    logprobs: bool = False
    timeout_s: float = 180.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DOCFLOW_", extra="ignore")

    database_url: str = "sqlite:///./data/docflow.db"
    redis_url: str = ""  # empty -> in-process worker thread (dev mode)
    data_dir: Path = Path("./data")

    # Provider: "openai" (any OpenAI-compatible endpoint: Ollama, OpenRouter, vLLM, OpenAI)
    #           "ocr"    (offline: Tesseract + rules, no model needed; useful for demo/baseline)
    #           "mock"   (tests)
    provider: str = "ocr"

    # Cascade: tiers are tried in order; we only escalate when validation fails or
    # confidence is low. JSON list of ModelTier. Defaults to a local Ollama model.
    tiers: list[ModelTier] = Field(
        default_factory=lambda: [
            ModelTier(
                name="local-small",
                base_url="http://localhost:11434/v1",
                model="qwen3-vl:8b",
                gpu_cost_per_hour=0.0,
            )
        ]
    )
    # Classifier can be a smaller/cheaper model; defaults to tier 0.
    classifier: ModelTier | None = None

    # Image preprocessing — the biggest lever on token cost.
    max_image_side: int = 1600
    max_pages: int = 4
    jpeg_quality: int = 85

    # Routing
    auto_approve_threshold: float = 0.90  # min confidence on critical fields (schemas.CRITICAL)
    min_classify_confidence: float = 0.70
    # The amount we pay must be tied to other numbers on the page (sum of lines, or
    # subtotal + tax) before it can go straight through. Turn off only for receipt-only flows.
    require_total_corroboration: bool = True
    # Without a PDF text layer or OCR, a value the model invented is indistinguishable from one
    # it read, so by default such documents always go to review.
    require_grounding: bool = True
    # Damaged documents: straighten tilted scans/photos at intake, and when a page reads
    # poorly, retry OCR (and payment-QR decoding) on cleaned-up copies of it.
    deskew: bool = True
    enhance_pages: bool = True
    # Fraction of auto-approved docs randomly sent to review anyway. This is how you
    # *measure* straight-through precision in production instead of assuming it.
    audit_rate: float = 0.03
    amount_tolerance: float = 0.02  # absolute currency units for sum checks

    # Budget guard (USD per calendar month). When 90% spent we stop escalating
    # to paid tiers; at 100% only tier 0 runs (keep it self-hosted).
    monthly_budget_usd: float = 50.0

    # API access. Empty = open (local use). When set, every /api/* call except /api/health
    # needs it as `X-API-Key: <key>`, `Authorization: Bearer <key>` or the docflow_key cookie
    # (the web UI asks for it once and stores the cookie).
    api_key: str = ""

    # ERP integration: approved docs are POSTed here (optional)
    webhook_url: str = ""
    webhook_secret: str = ""

    # Email intake (IMAP)
    imap_host: str = ""
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    imap_poll_s: int = 60

    @property
    def classifier_tier(self) -> ModelTier:
        return self.classifier or self.tiers[0]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    (s.data_dir / "files").mkdir(exist_ok=True)
    (s.data_dir / "pages").mkdir(exist_ok=True)
    return s
