export interface BatchResolveRequest {
  purls: string[]
  find_source_archive?: boolean
  force_refresh?: boolean
}

export type SourceArchiveMatch = 'exact' | 'near' | 'repository_only' | 'not_found' | 'no_version'

export interface ResolveResponse {
  purl: string
  repository_url: string | null
  warnings: string[]
  resolver: string
  found_by: string
  resolved_at: string
}

export interface BatchResolveItem extends ResolveResponse {
  error: string | null
  source_archive_url?: string | null
  source_archive_commit_url?: string | null
  source_archive_commit_sha?: string | null
  source_archive_match?: SourceArchiveMatch | null
  source_archive_reason?: string | null
  source_archive_ref?: string | null
  source_archive_ref_type?: string | null
  source_archive_matched_version?: string | null
  source_archive_resolver?: string
  source_archive_cached?: boolean
  source_archive_resolved_at?: string
}

export interface BatchResolveResponse {
  results: BatchResolveItem[]
}

export interface ErrorResponse {
  error: string
  detail?: string
}

export interface SettingsTokenSet {
  librariesio_api_key: boolean
  ecosystems_api_key: boolean
  llm_resolver_api_key: boolean
}

export interface SettingsResponse {
  validate_db_urls: boolean
  validate_sbom_refs: boolean
  sbom_multiple_vcs_behavior: string
  url_validation_timeout: number
  revalidation_cooldown_hours: number
  retry_max_attempts: number
  retry_base_cooldown_seconds: number
  log_level: string
  librariesio_enabled: boolean
  depsdev_enabled: boolean
  apk_resolver_enabled: boolean
  ecosystems_enabled: boolean
  ecosystems_max_requests_per_second: number
  batch_semaphore_limit: number
  batch_max_items: number
  job_ttl_hours: number
  connectivity_url: string
  connectivity_timeout: number
  json_indent: number
  llm_resolver_enabled: boolean
  llm_resolver_base_url: string | null
  llm_resolver_model: string | null
  llm_resolver_attempts_count: number
  llm_resolver_max_tool_rounds: number
  llm_resolver_timeout: number
  llm_resolver_verify_ssl: boolean
  llm_resolver_ca_bundle: string | null
  source_archive_timeout: number
  source_archive_concurrency: number
  token_set: SettingsTokenSet
}

export interface SettingsUpdate {
  validate_db_urls?: boolean
  validate_sbom_refs?: boolean
  sbom_multiple_vcs_behavior?: string
  url_validation_timeout?: number
  librariesio_enabled?: boolean
  librariesio_api_key?: string | null
  depsdev_enabled?: boolean
  apk_resolver_enabled?: boolean
  ecosystems_enabled?: boolean
  ecosystems_api_key?: string | null
  ecosystems_max_requests_per_second?: number
  revalidation_cooldown_hours?: number
  retry_max_attempts?: number
  retry_base_cooldown_seconds?: number
  log_level?: string
  batch_semaphore_limit?: number
  batch_max_items?: number
  job_ttl_hours?: number
  connectivity_url?: string
  connectivity_timeout?: number
  json_indent?: number
  llm_resolver_enabled?: boolean
  llm_resolver_base_url?: string | null
  llm_resolver_api_key?: string | null
  llm_resolver_model?: string | null
  llm_resolver_attempts_count?: number
  llm_resolver_max_tool_rounds?: number
  llm_resolver_timeout?: number
  llm_resolver_verify_ssl?: boolean
  llm_resolver_ca_bundle?: string | null
  source_archive_timeout?: number
  source_archive_concurrency?: number
}

export interface ImageItem {
  index: number
  name: string | null
  version: string | null
  description: string | null
  missing_components: boolean
  missing_name: boolean
  missing_version: boolean
  missing_properties: boolean
  missing_description: boolean
  duplicates_removed: number
}

export interface ImagesListResponse {
  was_transformed: boolean
  images: ImageItem[]
  images_list: unknown
}

export type JobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface JobRecord {
  job_id: string
  type: string
  status: JobStatus
  progress_current: number
  progress_total: number
  progress_phase: string | null
  input_filename: string | null
  summary: SbomSummary | null
  results: SbomResultItem[] | null
  error_message: string | null
  created_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface JobListResponse {
  jobs: JobRecord[]
}

export interface JobCreateResponse {
  job_id: string
  status: JobStatus
}

export interface IgnorePatternItem {
  field: string
  pattern: string
}

export interface ProvidedByPatternItem {
  field: string
  pattern: string
  provided_by: string
}

export interface LicensesFixOptions {
  filter_non_proprietary: boolean
  add_proprietary: boolean
  remove_proprietary_source_references: boolean
  add_patterns: IgnorePatternItem[]
}

export interface SbomSummary {
  total_purls: number
  found: number
  not_found: number
  skipped: number
  removed: number
  ignored: number
}

export interface SbomResultItem {
  purl: string
  status: 'found' | 'not_found' | 'removed' | 'ignored'
  repository_url: string | null
  found_by?: string
  resolver?: string
  name?: string
  version?: string
}

export interface SbomResponse {
  summary: SbomSummary
  results: SbomResultItem[]
  enriched_sbom: unknown
}

export interface PurlListResponse {
  rows: ResolveResponse[]
  total: number
  page: number
  page_size: number
}

export interface PurlUpdateRequest {
  purl?: string | null
  repository_url?: string | null
}

export interface PurlDeleteRequest {
  purls: string[]
}

export interface DeleteResponse {
  deleted: number
}

export interface ImportErrorItem {
  row: number
  error: string
}

export interface ImportResponse {
  imported: number
  skipped: number
  errors: ImportErrorItem[]
}

export interface ComponentsFixOptions {
  remove_leaf_missing_purl: boolean
  remove_leaf_invalid_purl: boolean
  remove_leaf_missing_version: boolean
  lowercase_purl: boolean
  purl_case_mode: 'sbom_checker' | 'purl_spec'
  filter_external_references: boolean
  filter_properties: boolean
  fill_missing_gost_properties: boolean
  add_provided_by: boolean
  provided_by_patterns: ProvidedByPatternItem[]
}

export interface OptionalFieldsFixOptions {
  keep: string[]
}

export interface SbomFixOptions {
  reorder: boolean
  set_spec_version: boolean
  spec_version: string
  increment_version: boolean
  add_timestamp: boolean
  add_manufacturer: boolean
  manufacturer: string
  components: ComponentsFixOptions
  licenses: LicensesFixOptions
  optional_fields: OptionalFieldsFixOptions
}

export type OptionalFieldStatus = 'mandatory' | 'optional' | 'additional'

export interface FstecField {
  path: string
  status: OptionalFieldStatus
  condition_key?: string
}

export interface OptionalFieldInfo {
  path: string
  status: OptionalFieldStatus
  count: number
}

export interface FieldCatalogResponse {
  fstec_fields: FstecField[]
  default_keep: string[]
}

export interface SbomFixStat {
  rule_id: string
  count: number
  field?: string | null
}

export interface SbomFixIssue {
  code: string
  path: string
  component: string | null
  details: Record<string, unknown>
}

export interface SbomFixResponse {
  changed: boolean
  fixed_sbom: unknown
  stats: SbomFixStat[]
  issues: SbomFixIssue[]
}

export interface SbomFixOptionsResponse {
  options: SbomFixOptions
}

export type LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'

export interface LogEntry {
  seq: number
  timestamp: string
  level: LogLevel
  logger: string
  job_id: string | null
  message: string
  exc_text: string | null
  pid: number
}

export interface LogStreamHello {
  session_id: string
  pid: number
  started_at: string
  buffer_size: number
  oldest_seq: number | null
  latest_seq: number | null
}

export interface LogResetEvent extends LogStreamHello {
  reason: 'buffer_overflow' | 'new_session'
}

export interface LogHistoryResponse extends LogStreamHello {
  entries: LogEntry[]
}
