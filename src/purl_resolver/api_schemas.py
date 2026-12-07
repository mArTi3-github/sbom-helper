from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .sbom.fixer import SbomFixOptions


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
    status: str | None = None
    max_size_mb: int | None = None


class HealthResponse(BaseModel):
    status: str


class VersionResponse(BaseModel):
    version: str
    git_sha: str | None = None
    build_date: str | None = None


class OkResponse(BaseModel):
    ok: bool = True


class DeletedResponse(BaseModel):
    deleted: int


class JobCreatedResponse(BaseModel):
    job_id: str
    status: str


class JobProgress(BaseModel):
    job_id: str
    type: str
    status: str
    progress_current: int
    progress_total: int
    progress_phase: str | None = None
    input_filename: str | None = None
    summary: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class JobDetailResponse(JobProgress):
    results: list[dict[str, Any]] | None = None


class JobListResponse(BaseModel):
    jobs: list[JobProgress]


class JobCancelResponse(BaseModel):
    job_id: str
    status: str


class JobDeletedResponse(BaseModel):
    job_id: str
    deleted: bool


class TokenSet(BaseModel):
    librariesio_api_key: bool
    ecosystems_api_key: bool
    llm_resolver_api_key: bool


class SettingsResponse(BaseModel):
    validate_db_urls: bool
    validate_sbom_refs: bool
    sbom_multiple_vcs_behavior: str
    url_validation_timeout: int
    revalidation_cooldown_hours: int
    retry_max_attempts: int
    retry_base_cooldown_seconds: float
    log_level: str
    librariesio_enabled: bool
    depsdev_enabled: bool
    apk_resolver_enabled: bool
    ecosystems_enabled: bool
    ecosystems_max_requests_per_second: float
    batch_semaphore_limit: int
    batch_max_items: int
    connectivity_url: str
    connectivity_timeout: int
    json_indent: Literal[1, 2, 4]
    job_ttl_hours: int
    llm_resolver_enabled: bool
    llm_resolver_base_url: str | None = None
    llm_resolver_model: str | None = None
    llm_resolver_attempts_count: int
    llm_resolver_timeout: float
    llm_resolver_verify_ssl: bool
    llm_resolver_ca_bundle: str | None = None
    llm_resolver_max_tool_rounds: int
    source_archive_timeout: float
    source_archive_concurrency: int
    token_set: TokenSet


class FstecFieldResponse(BaseModel):
    path: str
    status: str
    condition_key: str | None = None


class FieldCatalogResponse(BaseModel):
    fstec_fields: list[FstecFieldResponse]
    default_keep: list[str]


class AnalyzedFieldResponse(BaseModel):
    path: str
    status: str
    count: int


class AnalyzeResponse(BaseModel):
    fields: list[AnalyzedFieldResponse]


class FixStatResponse(BaseModel):
    rule_id: str
    count: int
    field: str | None = None


class FixIssueResponse(BaseModel):
    code: str
    path: str
    component: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class FixResponse(BaseModel):
    changed: bool
    fixed_sbom: dict[str, Any]
    stats: list[FixStatResponse]
    issues: list[FixIssueResponse]


class OptionsResponse(BaseModel):
    options: SbomFixOptions


class StatusResponse(BaseModel):
    status: str


class ImageInfoResponse(BaseModel):
    index: int
    name: str | None = None
    version: str | None = None
    missing_components: bool = False
    missing_name: bool = False
    missing_version: bool = False
    missing_properties: bool = False
    description: str | None = None
    missing_description: bool = False
    duplicates_removed: int = 0


class ImagesListResponse(BaseModel):
    was_transformed: bool
    images: list[ImageInfoResponse]
    images_list: dict[str, Any]


class LogEntryResponse(BaseModel):
    seq: int
    timestamp: str
    level: str
    logger: str
    job_id: str | None = None
    message: str
    exc_text: str | None = None
    pid: int


class LogSnapshotMeta(BaseModel):
    session_id: str
    pid: int
    started_at: str
    buffer_size: int
    oldest_seq: int | None = None
    latest_seq: int | None = None


class LogHistoryResponse(LogSnapshotMeta):
    entries: list[LogEntryResponse]
