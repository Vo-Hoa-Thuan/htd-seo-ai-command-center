"""Pydantic schemas & data transfer objects for HTD SEO AI Command Center (Compatible with Pydantic v1 & v2)."""
import json
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CompatBaseModel(BaseModel):
    def to_json_str(self) -> str:
        if hasattr(self, "model_dump"):
            return json.dumps(self.model_dump(), ensure_ascii=False)
        return json.dumps(self.dict(), ensure_ascii=False)


class ProductFactDTO(CompatBaseModel):
    product_code: str
    category: str
    attribute_group: str
    attribute_name: str
    attribute_value: str
    source_file: str
    sheet_name: str
    cell_or_range: str
    verification_status: str = "VERIFIED"


class KeywordMatchResultDTO(CompatBaseModel):
    master_id: int
    stt: int
    keyword: str
    category: str
    cluster: str
    search_intent: str
    priority: str
    excel_status: str
    recommended_action: str  # NEW, UPDATE, HOLD, MERGE_REVIEW, TECH_FIX
    matched_url: Optional[str] = None
    candidate_urls: List[str] = Field(default_factory=list)
    confidence: float = 0.0
    evidence_reason: str = ""


class OpportunityScoreBreakdownDTO(CompatBaseModel):
    position_opportunity: float = 0.0
    impression_opportunity: float = 0.0
    commercial_relevance: float = 0.0
    content_gap_score: float = 0.0
    technical_severity: float = 0.0
    effort_adjustment: float = 0.0
    evidence_confidence: float = 0.0
    total_score: float = 0.0
    data_source_label: str = "SNAPSHOT"  # LIVE, SNAPSHOT, DEMO
    explanation: str = ""


class QACheckItemDTO(CompatBaseModel):
    rule_code: str
    rule_name: str
    status: str  # PASS, WARNING, BLOCK
    message: str
    evidence: str = ""
    pillar: str = ""  # DATA_ACCURACY, TERMINOLOGY, TONE_EDITORIAL, WORDING_READABILITY, IMAGE_MEDIA, SEO_TECHNICAL


class QAReportDTO(CompatBaseModel):
    overall_status: str  # PASS, WARNING, BLOCK
    can_export_wp_draft: bool
    quality_score: int = 100
    pillar_scores: Dict[str, int] = Field(default_factory=dict)
    pillar_status: Dict[str, str] = Field(default_factory=dict)
    checks: List[QACheckItemDTO] = Field(default_factory=list)
    facts_to_recheck: List[str] = Field(default_factory=list)
    internal_links_verified: List[str] = Field(default_factory=list)
    unreplaced_image_placeholders: int = 0


# --- Phase 6: Advanced 15-Layer QA Schemas ---

class QASeverity:
    BLOCKER = "BLOCKER"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class QALayerStatus:
    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    NOT_VERIFIED = "NOT_VERIFIED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING = "PENDING"
    REVISION_REQUIRED = "REVISION_REQUIRED"
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    NEEDS_MANUAL_VERIFICATION = "NEEDS_MANUAL_VERIFICATION"


class QALayerType:
    DETERMINISTIC = "DETERMINISTIC"
    RULE_BASED = "RULE_BASED"
    AI_EDITORIAL = "AI_EDITORIAL"
    LLM_REVIEWED = "LLM_REVIEWED"
    INDEPENDENT_REVIEW = "INDEPENDENT_REVIEW"


class QAIssueDTO(CompatBaseModel):
    layer_id: str
    error_code: str
    severity: str  # BLOCKER, HIGH, MEDIUM, LOW
    message: str
    evidence: str = ""
    remediation: str = ""
    location: str = ""


class QALayerResultDTO(CompatBaseModel):
    layer_num: int
    layer_id: str
    layer_name: str
    layer_type: str  # DETERMINISTIC, AI_EDITORIAL, INDEPENDENT_REVIEW
    status: str  # PASS, WARNING, FAIL, BLOCKED, NOT_VERIFIED
    score: int = 100
    checks_passed: int = 0
    total_checks: int = 0
    execution_time_ms: float = 0.0
    issues: List[QAIssueDTO] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)


class QA15ReportDTO(CompatBaseModel):
    overall_status: str  # PASS, WARNING, FAIL, BLOCKED, READY_FOR_APPROVAL, REVISION_REQUIRED
    composite_score: int = 100
    can_deploy_or_approve: bool = False
    blocker_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    passed_layers_count: int = 0
    total_layers: int = 15
    content_hash: str = ""
    from_cache: bool = False
    tokens_used: int = 0
    cost_usd: float = 0.0
    execution_time_ms: float = 0.0
    layers: Dict[str, QALayerResultDTO] = Field(default_factory=dict)
    all_issues: List[QAIssueDTO] = Field(default_factory=list)
    all_warnings: List[str] = Field(default_factory=list)
    evaluated_at: str = ""

