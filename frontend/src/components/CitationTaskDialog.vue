<script setup lang="ts">
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import axios from 'axios'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { sourceFromHit, type SearchHit } from '../composables/useDocumentBrowser'
import { apiMessage, createTaskWithSources, type Task } from '../taskSources'
import TaskPickerDialog from './TaskPickerDialog.vue'

const props = defineProps<{
  token: string
  mode: 'create' | 'append'
  citations: readonly SearchHit[]
}>()
const emit = defineEmits<{
  cancel: []
  saved: [task: Task, count: number]
}>()
const api = useWorkspaceApi(props.token)
const dialog = ref<HTMLDialogElement>()
const titleInput = ref<HTMLInputElement>()
const title = ref('')
const dueDate = ref('')
const saving = ref(false)
const picking = ref(false)
const error = ref('')
const invalidTitle = ref(false)
const stale = ref(false)
const withoutSources = ref(false)

// 本窗口只读当前回答的引用，不读写资料库勾选或普通任务草稿。
const ids = ref(props.citations.map(s => s.chunk_id))
const selected = computed(() => props.citations.filter(s => ids.value.includes(s.chunk_id)))
const canSubmit = computed(() => !saving.value && !picking.value &&
  (selected.value.length > 0 || withoutSources.value))
const creating = props.mode === 'create'
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())

function cancel() {
  if (!saving.value && !picking.value) emit('cancel')
}

async function submit() {
  if (!canSubmit.value) return
  if (!creating) {
    picking.value = true
    return
  }
  if (!title.value.trim() || [...title.value.trim()].length > 200) {
    invalidTitle.value = true
    titleInput.value?.focus()
    return
  }
  saving.value = true
  error.value = ''
  const sourceIds = withoutSources.value ? [] : selected.value.map(s => s.chunk_id)
  try {
    const task = await createTaskWithSources(api, title.value, dueDate.value, sourceIds)
    emit('saved', task, sourceIds.length)
  } catch (e) {
    const status = axios.isAxiosError(e) ? e.response?.status : undefined
    if (status === 404) {
      stale.value = true
      error.value = '有引用已更新或不可访问，整项任务未保存。请重新勾选，或明确选择不关联来源。'
    } else {
      error.value = apiMessage(e, '未能确认保存结果，请先到「我的任务」核对。')
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <dialog ref="dialog" aria-labelledby="citation-task-title" @cancel.prevent="cancel">
    <form @submit.prevent="submit">
      <header>
        <h3 id="citation-task-title">{{ creating ? '从引用创建任务' : '添加到已有任务' }}</h3>
        <span>已选 {{ withoutSources ? 0 : selected.length }} / {{ citations.length }} 段</span>
      </header>
      <section>
        <div v-if="creating" class="fields">
          <label>任务标题
            <input ref="titleInput" v-model="title" type="text" placeholder="例如，撰写摘要" autofocus
              :disabled="saving" aria-required="true" :aria-invalid="invalidTitle"
              @input="invalidTitle = false" />
            <span v-if="invalidTitle" role="alert">任务标题需要 1～200 个字符。</span>
          </label>
          <label>截止日期（选填）
            <input v-model="dueDate" type="date" :disabled="saving" />
          </label>
        </div>
        <h4>选择任务来源</h4>
        <p>仅关联本次勾选的原文。资料库中的其他选择保持不变。</p>
        <label v-for="s in citations" :key="s.chunk_id" class="choice">
          <input type="checkbox" v-model="ids" :value="s.chunk_id" :disabled="saving || withoutSources"
            :aria-label="s.document_title + ' 第' + s.position + '段'" />
          <span><strong>{{ s.document_title }} · 第{{ s.position }}段</strong>
            <span class="excerpt">{{ s.content }}</span>
          </span>
        </label>
        <label v-if="stale" class="choice">
          <input type="checkbox" v-model="withoutSources" :disabled="saving" />
          不关联任何来源，仅创建任务
        </label>
      </section>
      <footer>
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-if="!selected.length && !withoutSources">请至少选择一段原文</p>
        <button type="button" :disabled="saving" @click="cancel">取消</button>
        <button class="primary" type="submit" :disabled="!canSubmit">
          {{ saving ? '正在保存…' : !creating ? '选择已有任务' : withoutSources ? '确认无来源创建' : '确认创建' }}
        </button>
      </footer>
    </form>
  </dialog>
  <TaskPickerDialog v-if="picking" :token="token" :sources="selected.map(sourceFromHit)"
    @cancel="picking = false"
    @added="(task, count) => emit('saved', task, count)" />
</template>

<style scoped>
dialog {
  padding: 0; box-sizing: border-box; width: min(640px, 94vw); max-width: 94vw;
  border: 1px solid var(--border); border-radius: 16px; background: var(--bg);
  color: var(--text-h); text-align: left; font-size: 15px; box-shadow: var(--shadow);
}
dialog::backdrop { background: rgb(20 13 33 / 45%); }
form { display: flex; flex-direction: column; max-height: 88dvh; }
header, footer { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; padding: 16px 22px; }
header { justify-content: space-between; border-bottom: 1px solid var(--border); }
h3, h4 { margin: 0; }
header span, p { color: var(--text); font-size: 14px; }
section { overflow-y: auto; overscroll-behavior: contain; padding: 18px 22px; }
.fields { display: grid; grid-template-columns: minmax(0, 1fr) 180px; gap: 14px; margin-bottom: 20px; }
input:not([type=checkbox]), button {
  border: 1px solid var(--border); border-radius: 8px; padding: 9px 12px;
  background: var(--bg); color: inherit; font: inherit;
}
.fields input { display: block; box-sizing: border-box; width: 100%; min-width: 0; margin-top: 5px; }
.choice {
  display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px; cursor: pointer;
  padding: 12px; margin-top: 10px; border: 1px solid var(--border); border-radius: 10px;
  overflow-wrap: anywhere;
}
.choice:has(:checked:enabled) { background: var(--tint); border-color: var(--line); }
.choice:has(:disabled) { opacity: .65; }
input[type=checkbox] { accent-color: var(--action); margin: 3px 0; width: 17px; height: 17px; }
strong { color: var(--accent); }
.excerpt { display: block; margin-top: 4px; white-space: pre-wrap; }
footer { border-top: 1px solid var(--border); justify-content: flex-end; }
footer p { margin-right: auto; }
[role=alert] { width: 100%; color: light-dark(#a13032, #ffaaaa); font-size: 14px; }
button { cursor: pointer; padding-inline: 18px; }
button.primary { background: var(--action); border-color: transparent; color: white; }
button:enabled:hover { border-color: var(--accent); }
button:disabled { opacity: .55; cursor: default; }
@media (max-width: 540px) {
  .fields { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  header, section, footer { padding: 12px 14px; }
}
</style>
