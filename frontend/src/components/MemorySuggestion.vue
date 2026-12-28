<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import Glyph from './Glyph.vue'
import MemoryWriter from './MemoryWriter.vue'

const props = defineProps<{ token: string; query: string; dismissed: ReadonlySet<string> }>()
const emit = defineEmits<{ dismiss: [text: string]; manage: [] }>()
const controller = new AbortController()
const api = useWorkspaceApi(props.token, controller.signal)
const candidate = ref('')
const saved = ref(false)
const writer = ref<InstanceType<typeof MemoryWriter>>()

onMounted(async () => {
  try {
    const { data } = await api.post<{ data: { suggestion: string | null } }>(
      '/api/memories/suggest', { query: props.query }, { timeout: 365_000 })
    const suggestion = data.data.suggestion
    if (!controller.signal.aborted && suggestion && props.query.includes(suggestion) && !props.dismissed.has(suggestion)) {
      candidate.value = suggestion
    }
  } catch {
    // 建议可缺省，保留已显示的问答和引用，不自动重试。
  }
})
onBeforeUnmount(() => controller.abort())

function finish(confirmed: boolean) {
  emit('dismiss', candidate.value)
  candidate.value = ''
  saved.value = confirmed
}
</script>

<template>
  <div aria-live="polite">
    <aside v-if="candidate" class="suggestion" aria-label="记忆建议">
      <Glyph name="qa" :size="21" />
      <div class="body">
        <strong>以后也希望我记住这点吗？</strong>
        <p>{{ candidate }}</p>
        <div class="actions">
          <small>来自本次提问 · 尚未保存</small>
          <button type="button" @click="finish(false)">忽略</button>
          <button type="button" class="review" @click="writer?.open(candidate)">编辑并确认</button>
        </div>
      </div>
    </aside>
    <p v-if="saved" class="saved" role="status">
      记忆已保存，下次提问时可用。
      <button type="button" @click="emit('manage')">查看记忆</button>
    </p>
  </div>
  <MemoryWriter ref="writer" :token="token" @saved="finish(true)" />
</template>

<style scoped>
.suggestion, .saved { margin-top: 16px; padding: 16px 18px; display: flex; align-items: flex-start; gap: 12px;
  border: 1px solid var(--accent-border); border-radius: 15px; background: var(--accent-bg);
  font-size: 14px; color: var(--accent); }
.body { flex: 1; min-width: 0; }
.body p { margin: 6px 0 10px; color: var(--text-h); font-size: 15px; line-height: 1.7; }
.actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px; }
small { color: var(--text); font-size: 13px; margin-right: auto; }
button { color: var(--label); border: none; padding: 8px 12px; border-radius: 9px; font: 550 14px/1.45 var(--sans); background: none; }
button:hover { background: var(--hover); }
button.review { background: var(--action); color: white; }
.review:hover { filter: brightness(1.1); }
.saved { align-items: center; flex-wrap: wrap; justify-content: space-between; padding-block: 9px; }
.saved button { color: inherit; text-decoration: underline; text-underline-offset: 3px; }
@media (max-width: 560px) {
  .suggestion { padding: 14px; gap: 8px; }
  small { flex-basis: 100%; font-size: 12px; }
}
</style>
