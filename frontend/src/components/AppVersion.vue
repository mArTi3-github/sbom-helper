<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { getVersion, type VersionInfo } from '../api/version'

const { t } = useI18n()
const info = ref<VersionInfo | null>(null)

onMounted(async () => {
  try {
    info.value = await getVersion()
  } catch {
    info.value = null
  }
})

function shortSha(sha: string): string {
  return sha.slice(0, 7)
}
</script>

<template>
  <span v-if="info" class="app-version" :title="t('common.appVersion')">
    <span class="app-version-sep"> · </span><span class="app-version-core">v{{ info.version }}</span>
    <span v-if="info.git_sha" class="app-version-sha"> · {{ shortSha(info.git_sha) }}</span>
    <span v-if="info.build_date" class="app-version-date"> · {{ info.build_date.slice(0, 10) }}</span>
  </span>
</template>
