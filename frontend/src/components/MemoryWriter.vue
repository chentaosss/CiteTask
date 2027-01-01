<script setup lang="ts">
import axios from 'axios'
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useWorkspaceApi } from '../composables/useWorkspaceApi'

export type CustomMemory = {
  id: number
  preference_key: 'custom'
  value: string
  enabled: boolean
  updated_at: string
  effect: string
}
const props = defineProps<{ token: string }>()
const emit = defineEmits<{ saved: [row: CustomMemory]; deleted: [id: number]; stale: [] }>()
const controller = new AbortController()
const api = useWorkspaceApi(props.token, controller.signal)
const dialog = ref<HTMLDialogElement>()
const input = ref<HTMLTextAreaElement>()
const current = ref<CustomMemory>()
const deleting = ref(false)
const draft = ref('')
const busy = ref(false)
const error = ref('')
const length = computed(() => [...draft.value.trim()].length)
const title = computed(() => deleting.value ? '删除记忆' : current.value ? '编辑记忆' : '添加记忆')

async function open(value = '', row?: CustomMemory, remove = false) {
  if (busy.value || dialog.value?.open) return
  current.value = row
  deleting.value = remove
  draft.value = value
  error.value = ''
  await nextTick()
  dialog.value?.showModal()
  input.value?.focus()
}
defineExpose({ open })

function close() {
  dialog.value?.close()
  draft.value = ''
  current.value = undefined
}

async function submit() {
  if (busy.value || (!deleting.value && (!length.value || length.value > 200))) return
  const row = current.value
  busy.value = true
  error.value = ''
  try {
    const path = '/api/memories'
    if (deleting.value && row) {
      await api.delete(path + '/' + row.id)
      emit('deleted', row.id)
    } else {
      const value = draft.value.trim()
      const response = row
        ? await api.put(path + '/' + row.id, { value })
        : await api.post(path, { preference_key: 'custom', value })
      emit('saved', response.data.data)
    }
    close()
  } catch (e) {
    const response = axios.isAxiosError(e) ? e.response : undefined
    error.value = response?.data?.message || '操作未完成，请检查连接后重试。'
    if (response?.status === 404 || response?.status === 409) emit('stale')
  } finally {
    busy.value = false
  }
}
onBeforeUnmount(() => {
  controller.abort()
  dialog.value?.close()
})
</script>

<template>
  <dialog ref="dialog" :aria-label="title" @cancel.prevent="!busy && close()">
    <form @submit.prevent="submit">
      <h3>{{ title }}</h3>
      <template v-if="deleting">
        <p class="preview">{{ current?.value }}</p>
        <p>删除后无法恢复。只想暂时不用，可以改为停用。</p>
      </template>
      <template v-else>
        <label>希望我记住什么？
          <textarea ref="input" v-model="draft" :disabled="busy" rows="4"
            placeholder="例如，以后叫我小林。回答时分点列出，语气轻松一点。" />
        </label>
        <div class="meta">
          <span>{{ current && !current.enabled ? '保存后仍为停用状态' : '从下次提问开始使用' }}</span>
          <span :class="{ over: length > 200 }">{{ length }} / 200</span>
        </div>
        <p>用自己的话写就好。比如「我容易忘记时间，问到截止日期时，请在最后考考我」。本地模型会结合问题判断何时使用。请勿填写密码等敏感信息。</p>
      </template>
      <p v-if="error" role="alert">{{ error }}</p>
      <footer>
        <button type="button" :disabled="busy" @click="close">取消</button>
        <button type="submit" :disabled="busy || (!deleting && (!length || length > 200))"
          :class="deleting ? 'remove' : 'primary'">
          {{ busy ? '正在提交…' : deleting ? '确认删除' : '确认保存' }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
dialog { background: var(--bg); color: var(--text); padding: 25px; box-sizing: border-box; width: min(480px, 92vw);
  border: 1px solid var(--border); border-radius: 18px; box-shadow: var(--shadow); font: 14px/1.6 var(--sans); text-align: left; }
dialog::backdrop { background: rgb(20 12 35 / 40%); }
h3 { font-size: 21px; color: var(--text-h); margin: 0 0 16px; }
label { color: var(--text-h); font-size: 16px; }
textarea, .preview { display: block; width: 100%; margin-top: 9px; padding: 12px; border: 1px solid var(--border);
  border-radius: 12px; background: var(--code-bg); color: var(--text-h); font: inherit; box-sizing: border-box;
  resize: vertical; overflow-wrap: anywhere; white-space: pre-wrap; }
textarea:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
.meta, footer { display: flex; align-items: center; gap: 12px; }
.meta { justify-content: space-between; margin: 6px 0 12px; font-size: 13px; }
.preview { margin-bottom: 14px; }
[role=alert], .over { color: light-dark(#ac303d, #ffa6ad); margin-top: 8px; }
footer { margin-top: 20px; justify-content: flex-end; }
button { cursor: pointer; border-radius: 9px; font: inherit; padding: 8px 16px; border: 1px solid var(--border);
  color: var(--text-h); background: var(--bg); }
.primary, .remove { color: white; background: var(--action); border-color: transparent; font-weight: 600; }
.remove { background: #aa2e3b; }
button:disabled { opacity: .55; cursor: not-allowed; }
</style>
