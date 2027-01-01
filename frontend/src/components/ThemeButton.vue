<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import Glyph from './Glyph.vue'

const system = matchMedia('(prefers-color-scheme: dark)')
const dark = ref(system.matches)
const root = document.documentElement
let manual = root.dataset.themeChoice
try {
  manual ??= localStorage.getItem('workspace-theme') ?? undefined
} catch { /* 禁用本地存储时仍保留本页选择 */ }
if (manual) dark.value = manual === 'dark'

function followSystem() {
  if (!manual) dark.value = system.matches
}
system.addEventListener('change', followSystem)
onBeforeUnmount(() => system.removeEventListener('change', followSystem))
watch(dark, value => {
  // Teleport 到 body 的资料和任务对话框沿用工作区配色。
  root.dataset.workspace = value ? 'dark' : 'light'
}, { immediate: true })

function switchTheme() {
  dark.value = !dark.value
  manual = root.dataset.themeChoice = dark.value ? 'dark' : 'light'
  try { localStorage.setItem('workspace-theme', manual) } catch { /* 仅本页生效 */ }
}
</script>

<template>
  <button type="button" class="theme" :aria-label="dark ? '切换浅色模式' : '切换深色模式'"
    :title="dark ? '切换浅色模式' : '切换深色模式'" @click="switchTheme">
    <Glyph :name="dark ? 'sun' : 'moon'" :size="19" />
  </button>
</template>

<style scoped>
button.theme { display: grid; place-items: center; color: var(--label); background: var(--bg);
  border: 1px solid var(--border); border-radius: 50%; width: 38px; height: 38px; flex: none; }
button.theme:hover { color: var(--accent); border-color: var(--accent); }
</style>
