import { apiFetch } from './client'

export interface VersionInfo {
  version: string
  git_sha: string | null
  build_date: string | null
}

export function getVersion(): Promise<VersionInfo> {
  return apiFetch<VersionInfo>('/api/v1/version')
}
