<script setup lang="ts">
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import axios from 'axios'
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import WorkspaceSky from './WorkspaceSky.vue'
import QuestionScope from './QuestionScope.vue'
import MemorySuggestion from './MemorySuggestion.vue'
import Glyph from './Glyph.vue'
import type { SearchHit } from '../composables/useDocumentBrowser'
import type { Task } from '../taskSources'
import CitationTaskDialog from './CitationTaskDialog.vue'
import MemoryWriter, { type CustomMemory } from './MemoryWriter.vue'

const props = defineProps<{
  token: string; libraryVersion: number; username: string; active: boolean; empty: boolean; count?: number
  suggestionsEnabled: boolean
}>()
const api = useWorkspaceApi(props.token)
const emit = defineEmits<{
  'locate-source': [source: SearchHit]
  library: [action: 'add' | 'search']
  'task-created': []
  'view-task': [id: number]
  'manage-memory': []
}>()

const headings = {
  empty: '资料库还是空的',
  not_ready: '资料正在准备中',
  insufficient: '依据不足',
  needs_review: '需要核对原文',
  generation_failed: '未能生成可靠回答',
  sources_changed: '资料已变化',
}
type Result = {
  ready: number
  total: number
  context?: string
  resolved_query?: string
  citations: SearchHit[]
  candidates: SearchHit[]
  applied_preferences?: {
    answer_order?: 'tasks_first' | 'conclusion_first'
    answer_detail?: 'brief' | 'expanded'
    custom?: string[]
    reminders?: string[]
    study_note?: string
    memory_status?: 'applied' | 'no_match' | 'unavailable'
  }
} & (
  | { status: 'answered'; answer: string; answer_mode: 'excerpt' | 'generated' | 'derived' }
  | { status: keyof typeof headings; answer: null; answer_mode: null }
)
type ResponseBody = { message: string; data: Result }

const prompts = [
  ['概要的篇幅有限制吗？', '交付时，源代码和建库脚本要压成哪种格式？', '中期检查的材料什么时候交？'],
  ['报告封面需要写哪些信息？', '参考文献至少要列出几篇？', '期末答辩要汇报多久？'],
  ['摘要用什么字体？', '实验报告需要交纸质版吗？', '中期检查和期末答辩的截止时间有什么区别？'],
]
const exampleIndex = ref(0)
const symbols = ['file', 'layers', 'clock'] as const
const greeting = ref('')
const today = ref('')
watch(() => props.active, active => {
  if (!active) return
  const now = new Date()
  today.value = now.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' })
  const hour = now.getHours()
  greeting.value = hour < 6 ? '夜深了' : hour < 12 ? '上午好' : hour < 14 ? '中午好' : hour < 18 ? '下午好' : '晚上好'
}, { immediate: true })
const input = ref<HTMLTextAreaElement>()
const draft = ref('')
const writer = ref<InstanceType<typeof MemoryWriter>>()
const memoryCommand = computed(() => {
  const match = draft.value.trim().match(/^(?:请|帮我|请帮我)?记住(?:[，,：:、。\s]*)/)
  if (!match || /[？?]$/.test(draft.value.trim())) return undefined
  return draft.value.trim().slice(match[0].length).trim()
})

function memorySaved(row: CustomMemory) {
  focused.value = false
  draft.value = ''
  reset()
  notice.value = '记忆已保存。' + row.effect + '。可在「回答偏好」中编辑、停用或删除。'
}
const length = computed(() => [...draft.value.trim()].length)
const request = shallowRef<AbortController>()
const result = shallowRef<Result>()
type Turn = { question: string; answer: string; sources: SearchHit[]; resolved?: string }
const history = shallowRef<Turn[]>([])
const context = ref('')
const earlier = computed(() => result.value?.status === 'answered' ? history.value.slice(0, -1) : history.value)
const notice = ref('')
const error = ref('')
const invalid = ref(false)
const taskMode = ref<'create' | 'append'>()
const receipt = ref<{ id: number; message: string }>()
const focused = ref(false)
const copied = ref('')
let copyTimeout: number | undefined
const suggestionQuery = ref('')
// 仅本次登录期间用于避免反复提示，登出后随面板释放。
const dismissed = new Set<string>()
watch(() => props.active, active => {
  if (!active) suggestionQuery.value = ''
})
async function copyAnswer() {
  const data = result.value
  if (data?.status !== 'answered') return
  try {
    await navigator.clipboard.writeText(data.answer)
    if (result.value === data) copied.value = '已复制'
  } catch {
    if (result.value === data) copied.value = '请手动复制'
  }
  if (result.value !== data) return
  clearTimeout(copyTimeout)
  copyTimeout = window.setTimeout(() => { copied.value = '' }, 2600)
}

const canInsert = computed(() => !request.value && memoryCommand.value === undefined)
defineExpose({ insertTitle: (title: string) => insertTitle(title, true), canInsert })

function insertTitle(title: string, fromLibrary = false) {
  if (!canInsert.value) return
  // 从资料库发起新提问时保留已回答的轮次，未提交的问题仍可继续编辑。
  if (result.value?.status === 'answered' && fromLibrary) draft.value = ''
  const marker = '《' + title + '》'
  fill(draft.value.includes(marker) ? draft.value : marker + draft.value)
}

// 使用这次回答返回的选项。修改设置不会重排屏幕上已经生成的结果。
const applied = computed(() => result.value?.status === 'answered' ? result.value.applied_preferences : undefined)
const preferenceText = computed(() => {
  const labels = []
  if (applied.value?.answer_order === 'tasks_first') labels.push('先列待办')
  if (applied.value?.answer_order === 'conclusion_first') labels.push('先给结论')
  if (applied.value?.answer_detail === 'brief') labels.push('简明回答')
  if (applied.value?.answer_detail === 'expanded') labels.push('详细说明')
  if (applied.value?.custom?.length) labels.push('自定义记忆（' + applied.value.custom.join('、') + '）')
  return labels.join(' · ')
})

function savedTask(task: Task, count: number) {
  const created = taskMode.value === 'create'
  taskMode.value = undefined
  receipt.value = {
    id: task.id,
    message: created
      ? `已创建「${task.title}」${count ? '，关联 ' + count + ' 段原文' : '，无来源'}`
      : `已向「${task.title}」添加 ${count} 段原文`,
  }
  if (created) emit('task-created')
}

const sources = computed(() => {
  const data = result.value
  if (!data) return []
  if (data.status === 'answered') return data.citations
  return ['insufficient', 'needs_review', 'generation_failed'].includes(data.status)
    ? data.candidates : []
})

function reset() {
  suggestionQuery.value = ''
  copied.value = ''
  taskMode.value = undefined
  receipt.value = undefined
  result.value = undefined
  notice.value = ''
  error.value = ''
  invalid.value = false
}

function fill(text: string) {
  if (!text) focused.value = false
  reset()
  draft.value = text
  nextTick(() => {
    input.value?.focus()
    input.value?.setSelectionRange(text.length, text.length)
  })
}

function newQuestion() {
  context.value = ''
  history.value = []
  fill('')
}

function followUp() {
  reset()
  draft.value = ''
  nextTick(() => {
    input.value?.focus({ preventScroll: true })
    input.value?.closest('form')?.scrollIntoView({ block: 'nearest' })
  })
}

function cancel() {
  request.value?.abort()
  request.value = undefined
  notice.value = '已停止等待，可以修改问题或重新提问。'
}

// 切换面板保留问题，资料发生写入时撤下旧答案。
watch(() => props.libraryVersion, () => {
  if (!request.value && !result.value && !history.value.length && !context.value) return
  cancel()
  newQuestion()
  notice.value = '资料库已更新，请重新提问。'
})
onBeforeUnmount(() => {
  clearTimeout(copyTimeout)
  request.value?.abort()
})

async function ask() {
  if (request.value) return
  if (memoryCommand.value !== undefined) {
    await writer.value?.open(memoryCommand.value)
    return
  }
  reset()
  const query = draft.value.trim()
  if (!length.value || length.value > 1000) {
    invalid.value = true
    error.value = query ? '问题超过 1000 字，请缩短后再提问。' : '请先输入问题。'
    input.value?.focus()
    return
  }
  const current = new AbortController()
  focused.value = true
  request.value = current
  if (props.active) nextTick(() => input.value?.closest('form')?.scrollIntoView({ block: 'nearest' }))
  try {
    const { data: body } = await api.post<ResponseBody>('/api/qa', { query, context: context.value }, {
      signal: current.signal,
      // 嵌入、生成与引用复核可能涉及多次本地推理。
      timeout: 420_000,
    })
    if (current.signal.aborted) return
    const data = body.data
    if (data.status === 'answered') {
      if (!data.answer?.trim() || !data.citations?.length ||
          !['excerpt', 'generated', 'derived'].includes(data.answer_mode)) {
        error.value = '回答或引用不完整，请重试或检索原文。'
        return
      }
    } else if (!Object.hasOwn(headings, data.status)) {
      error.value = '无法识别问答结果，请重试。'
      return
    }
    if (data.status === 'answered') {
      context.value = data.context ?? ''
      history.value = [...history.value, {
        question: query, answer: data.answer, sources: data.citations, resolved: data.resolved_query,
      }].slice(-6)
    } else if (data.context) {
      context.value = data.context
    } else if (data.status === 'sources_changed' || (data.status === 'needs_review' && body.message.includes('对话已失效'))) {
      context.value = ''
      history.value = []
    }
    result.value = data
    notice.value = body.message
    // 先呈现结果，另行分析本轮用户原话。换题、离开面板或退出后会卸载建议组件。
    if (props.active && props.suggestionsEnabled && ['answered', 'insufficient', 'needs_review', 'empty'].includes(data.status)) {
      suggestionQuery.value = query
    }
  } catch (e) {
    if (current.signal.aborted) return
    const response = axios.isAxiosError(e) ? e.response : undefined
    invalid.value = response?.status === 400
    error.value = response?.status === 503
      ? '本地检索服务暂时不可用，请稍后重试或使用关键词检索。'
      : (invalid.value && response?.data?.message) || '问答请求失败，请检查本地服务后重试。'
  } finally {
    if (request.value === current) request.value = undefined
  }
}
</script>

<template>
  <section class="qa" :class="{ focused }" aria-labelledby="qa-title">
    <header>
      <template v-if="!focused">
        <div class="intro">
          <div class="date"><Glyph name="calendar" :size="16" />{{ today }}</div>
          <h2 id="qa-title">{{ greeting }}，{{ username }}</h2>
          <p v-if="empty">添加第一份课程资料，开始提问。</p>
          <p v-else>从{{ count ? ' ' + count + ' 份' : '' }}课程资料中找答案，随时回看原文。</p>
        </div>
        <WorkspaceSky v-if="active" />
      </template>
      <template v-else>
        <h2 id="qa-title">向课程资料提问</h2>
        <button v-if="!request" class="secondary" type="button" @click="newQuestion"><Glyph name="add" :size="17" />新问题</button>
      </template>
    </header>
    <section v-if="earlier.length" class="history" aria-label="最近问答">
      <details v-for="(turn, i) in earlier" :key="i" :open="i === earlier.length - 1">
        <summary>{{ turn.question }}</summary>
        <p>{{ turn.answer }}</p>
        <button v-for="item in turn.sources" :key="item.chunk_id" type="button" @click="emit('locate-source', item)">
          {{ item.document_title }} · 第{{ item.position }}段 ↗
        </button>
      </details>
    </section>
    <form @submit.prevent="ask" class="composer">
      <textarea ref="input" v-model="draft" :rows="focused ? 1 : 3" aria-label="问题" :aria-invalid="invalid"
        :aria-describedby="error ? 'question-error' : undefined" aria-keyshortcuts="Control+Enter Meta+Enter"
        :readonly="!!request" :placeholder="context ? '继续追问，或点击「新问题」切换话题' : '输入你的问题，或用「记住…」添加偏好'" @input="reset"
        @keydown.ctrl.enter.prevent="!$event.isComposing && ask()"
        @keydown.meta.enter.prevent="!$event.isComposing && ask()" />
      <div class="tools">
        <template v-if="!request">
          <button type="button" class="upload" aria-label="添加课程资料" title="添加课程资料" @click="emit('library','add')">
            <Glyph name="add" :size="19" />
          </button>
          <QuestionScope v-if="memoryCommand === undefined" :token="token" @insert="insertTitle" @add="emit('library','add')" />
        </template>
        <span class="spacer"></span>
        <span v-if="draft" :class="{ over: length > 1000 }">{{ length }} / 1000</span>
        <button v-if="request" type="button" class="secondary" @click="cancel">停止等待</button>
        <template v-else>
          <button v-if="draft" type="button" class="clear" @click="followUp">清空</button>
          <span v-else class="shortcut"><kbd>Ctrl</kbd> + <kbd>Enter</kbd></span>
          <button class="primary" type="submit">
            {{ memoryCommand !== undefined ? '确认记忆' : result || (error && !invalid) ? '重新提问' : context ? '追问' : '提问' }}
            <Glyph name="send" :size="17" />
          </button>
        </template>
      </div>
    </form>
    <MemoryWriter ref="writer" :token="token" @saved="memorySaved" />
    <p v-if="memoryCommand !== undefined" class="memory-hint">下一步可编辑内容，确认保存后才会记住。</p>

    <div role="status">
      <p v-if="request" class="waiting"><Glyph class="spin" name="refresh" :size="17" />正在检索资料并核对回答，本地模型首次加载可能需要几十秒。</p>
      <p v-else-if="notice && !result" class="waiting">{{ notice }}</p>
    </div>
    <p v-if="error" id="question-error" role="alert">{{ error }}</p>
    <div v-if="result" aria-live="polite" class="result" :class="{ uncertain: result.status !== 'answered' }">
      <template v-if="result.status === 'answered'">
        <h3><Glyph name="qa" />回答 <small>{{ result.answer_mode === 'excerpt' ? '原文摘录' : result.answer_mode === 'derived' ? '依据原文推算' : '模型生成' }}</small></h3>
        <p v-if="result.resolved_query" class="resolved">本轮理解 · {{ result.resolved_query }}</p>
        <p v-if="preferenceText" class="preferences">本次偏好 · {{ preferenceText }}</p>
        <p class="answer">{{ result.answer }}</p>
        <div class="answer-tools">
          <button v-if="context" type="button" @click="followUp"><Glyph name="reply" :size="16" />继续追问</button>
          <button class="copy" type="button" aria-live="polite" @click="copyAnswer">
            <Transition name="swap" mode="out-in">
              <Glyph v-if="copied === '已复制'" name="check" :size="16" />
              <Glyph v-else name="copy" :size="16" />
            </Transition>{{ copied || '复制回答' }}
          </button>
          <button v-if="applied?.memory_status" type="button" @click="emit('manage-memory')">
            <Glyph name="memories" :size="15" />管理记忆
          </button>
        </div>
        <aside v-if="applied?.study_note" class="study-note">
          <strong>给你的学习提示</strong>
          <small>本地模型生成，仅供学习参考</small>
          <p>{{ applied.study_note }}</p>
        </aside>
        <p v-if="applied?.memory_status === 'unavailable'" class="preferences">本次未能完成记忆处理，已保留资料回答。</p>
        <p v-else-if="applied?.memory_status === 'no_match'" class="preferences">本次未使用自定义记忆。</p>
        <aside v-if="applied?.reminders?.length" class="personal">
          <strong>你的个人提醒</strong>
          <p v-for="(text, i) in applied.reminders" :key="i">{{ text }}</p>
        </aside>
      </template>
      <template v-else>
        <h3><Glyph name="search" />{{ headings[result.status] }}</h3>
        <p>{{ notice }}</p>
        <p v-if="result.context && result.resolved_query" class="resolved">待核对 · {{ result.resolved_query }}</p>
        <button v-if="result.context" type="button" @click="followUp"><Glyph name="reply" :size="16" />继续追问</button>
      </template>
      <p class="coverage" v-if="result.ready < result.total && result.ready > 0">
        仅 {{ result.ready }} / {{ result.total }} 个片段可检索，本次结果未覆盖全部资料。
      </p>
    </div>
    <MemorySuggestion v-if="suggestionQuery && suggestionsEnabled" :key="suggestionQuery" :token="token"
      :query="suggestionQuery" :dismissed="dismissed" @dismiss="dismissed.add($event)"
      @manage="emit('manage-memory')" />
    <div v-if="(result && result.status !== 'answered') || (error && !invalid)" class="fallback">
      <button v-if="result?.status === 'empty' || result?.status === 'insufficient'"
        type="button" class="secondary" @click="emit('library', 'add')">新增资料</button>
      <button v-if="result?.status !== 'empty'" type="button" class="secondary"
        @click="emit('library', 'search')">去资料库检索原文</button>
    </div>

    <div class="sources" v-if="result && sources.length">
      <div class="source-heading">
        <h4><Glyph name="book" :size="17" />{{ result.status === 'answered' ? '引用原文' : '待核对的候选段落' }} · {{ sources.length }}</h4>
        <div v-if="result.status === 'answered'" class="task-actions">
          <button type="button" class="secondary" @click="taskMode = 'create'"><Glyph name="tasks" :size="16" />从引用创建任务</button>
          <button type="button" @click="taskMode = 'append'">添加到已有任务</button>
        </div>
      </div>
      <div v-if="receipt" class="receipt" role="status">
        <span>{{ receipt.message }}</span>
        <button type="button" @click="emit('view-task', receipt.id)">查看任务详情 →</button>
      </div>
      <p v-if="result.status !== 'answered'">这些段落可能相关，请打开原文自行核对。</p>
      <button v-for="(source, index) in sources" :key="source.chunk_id" type="button"
        class="source" :class="{ candidate: result.status !== 'answered' }" @click="emit('locate-source', source)">
        <span class="number">{{ index + 1 }}</span>
        <span><strong>{{ source.document_title }} · 第{{ source.position }}段</strong>
          <span v-if="applied?.answer_detail !== 'brief'" class="preview"
            :class="{ expanded: applied?.answer_detail === 'expanded' }">{{ source.content }}</span></span>
        <span class="open">查看原文 ↗</span>
      </button>
      <CitationTaskDialog v-if="taskMode && result.status === 'answered'" :mode="taskMode"
        :token="token" :citations="result.citations" @saved="savedTask"
        @cancel="taskMode = undefined" />
    </div>

    <button v-if="empty && !focused && !draft && !notice" type="button" class="onboarding" @click="emit('library','add')">
      <span class="symbol"><Glyph name="upload" /></span>
      <span><strong>导入课程资料</strong><small>Word、PDF、Markdown、TXT</small></span>
      <Glyph name="right" :size="17" />
    </button>
    <div v-else-if="!focused && !notice && !error && !draft" class="examples">
      <div class="suggest-heading">
        <h3><Glyph name="light" :size="17" />试试这样问</h3>
        <button type="button" @click="exampleIndex = (exampleIndex+1) % prompts.length">
          <Glyph name="refresh" :size="15" />换一组
        </button>
      </div>
      <div class="suggestions" :key="exampleIndex">
        <button v-for="(example,i) in prompts[exampleIndex]" :key="example" type="button" @click="fill(example)">
          <span class="symbol"><Glyph :name="symbols[i]!" :size="20" /></span>
          <span>{{ example }}</span><Glyph class="arrow" name="enter" :size="17" />
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.qa {
  --tint: var(--accent-bg);
  width: min(87%, 856px); margin: 0 auto 52px; overflow-wrap: anywhere;
}
header {
  display: grid; grid-template-columns: minmax(0,1fr) 46%; align-items: center;
  margin: clamp(30px, 11vh - 38px, 112px) 0 0;
}
.intro { padding-bottom: 22px; }
@media(min-width:761px) and (max-width:920px) { .intro p { font-size: 14px; } }
.date { display: flex; align-items: center; gap: 8px; color: var(--accent); font-size: 14px; font-weight: 550; }
header p { margin-top: 9px; color: var(--text); font-size: 16px; }
h2 { font: bold clamp(30px,3.2vw,44px)/1.3 var(--serif); margin-top: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
h4 { display: flex; align-items: center; gap: 8px; }
.tools, h3, .fallback, button, .focused header, .suggest-heading { display: flex; align-items: center; gap: 10px; }
.focused header { justify-content: space-between; text-align: left; margin: 24px 0 19px; }
.focused h2 { margin: 0; font-size: 25px; }
h3, h4 { color: var(--text-h); font-weight: 600; margin: 0 0 10px; }
h3 { font-size: 19px; }
h4 { font-size: 15px; }
button {
  cursor: pointer; background: none; border: 0; color: inherit; font: inherit; text-align: left;
  padding: 6px 0; overflow-wrap: anywhere;
}
button:hover { color: var(--accent); }
.composer {
  position: relative; border-radius: 18px; border: 1px solid var(--line);
  background: var(--bg); padding: 22px 21px 17px;
  box-shadow: var(--shadow), 0 4px 0 var(--active); transition: box-shadow .18s;
}
.composer:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--active), var(--shadow); }
.composer:has([aria-invalid=true]) { border-color: var(--danger); }
.focused .composer { padding-block: 16px 13px; }
.focused textarea { min-height: 32px; }
textarea {
  display: block; width: 100%; box-sizing: border-box; resize: none; min-height: 74px;
  border: 0; background: none; color: var(--text-h); font: inherit; font-size: 17px; padding: 0 2px; outline: none;
  field-sizing: content; max-height: min(35dvh, 280px);
}
textarea::placeholder { color: var(--muted); }
.tools { margin-top: 12px; font-size: 13px; color: var(--muted); font-variant-numeric: tabular-nums; }
.spacer { flex: 1; }
.tools .upload { border-radius: 10px; background: var(--hover); color: var(--label); padding: 8px; }
.tools .upload:hover { background: var(--active); color: var(--accent); }
.shortcut { font-size: 12px; margin-right: 5px; }
.qa .tools .primary { border-radius: 12px; padding: 10px 18px; }
.answer-tools { display: flex; flex-wrap: wrap; gap: 8px 20px; padding-top: 10px; border-top: 1px solid var(--border); margin-top: 16px; }
.answer-tools button { color: var(--accent); font-size: 14px; gap: 6px; }
.history { margin-bottom: 16px; font-size: 14px; overflow-wrap: anywhere; }
.history details { border-left: 2px solid var(--border); padding: 6px 14px; }
.history summary { cursor: pointer; color: var(--text-h); font-weight: 600; }
.history p { margin: 6px 0; white-space: pre-wrap; color: var(--label); line-height: 1.7; }
.history button { font-size: 13px; color: var(--accent); padding: 5px 10px 5px 0; text-align: left; }
.resolved { color: var(--muted); font-size: 13px; margin: 9px 0; overflow-wrap: anywhere; }
.result { border: 1px solid var(--border); padding: 20px 24px; border-radius: 17px; background: var(--bg); }
.sources .source { background: var(--bg); }
.memory-hint { font-size: 14px; margin-top: 10px; color: var(--accent); }
.personal { margin-top: 14px; font-size: 14px; color: var(--text); border-left: 3px solid var(--accent); padding: 3px 12px; }
.personal strong { color: var(--accent); }
.study-note { margin-top: 16px; padding: 14px 16px; border-radius: 12px; background: color-mix(in srgb, var(--accent) 8%, transparent); overflow-wrap: anywhere; }
.study-note strong { color: var(--accent); font-size: 14px; margin-right: 10px; }
.study-note small { display: inline-block; color: var(--text); font-size: 12px; }
.study-note p { margin: 6px 0 0; line-height: 1.7; }
.secondary { border-radius: 9px; padding: 8px 14px; font-size: 14px; font-weight: 550; gap: 6px; }
.secondary, small, .number { background: var(--tint); color: var(--accent); }
.secondary:hover, .source:hover { background: var(--tint); box-shadow: inset 0 0 0 1px var(--line); }
.result { margin-top: 20px; }
.result h3 svg { color: var(--accent); }
.uncertain { background: var(--highlight); border-color: transparent; color: var(--label); }
.uncertain h3 svg, .candidate strong, .candidate .open { color: var(--gold); }
.candidate .number { color: var(--gold); background: var(--highlight); }
.answer-tools button:hover { text-decoration: underline; }
.swap-enter-active,.swap-leave-active { transition: transform .12s,opacity .12s; }
.swap-enter-from,.swap-leave-to { opacity: 0; transform: rotate(-30deg) scale(.6); }
.spin { animation: spin 1.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.waiting { display: flex; gap: 10px; align-items: center; font-size: 14px; }
.examples { margin-top: clamp(23px,4vh,44px); }
.onboarding { margin-top: 26px; padding: 17px; border: 1px dashed var(--line); border-radius: 16px; width: 100%; background: var(--bg); --icon: var(--accent); gap: 14px; }
.onboarding:hover { border-color: var(--accent); }
.onboarding strong { color: var(--text-h); font-size: 16px; }
.onboarding small { display: block; padding: 0; background: none; color: var(--text); }
.onboarding > svg { margin-left: auto; }
.suggest-heading { justify-content: space-between; margin-bottom: 12px; }
.suggest-heading h3 { color: var(--label); font-size: 15px; gap: 7px; margin: 0; }
.suggest-heading h3 svg { color: var(--accent); }
.suggest-heading button { font-size: 13px; gap: 6px; }
.suggestions { display: grid; gap: 14px; grid-template-columns: repeat(3, minmax(0,1fr)); animation: show-options .25s ease-out; }
@keyframes show-options { from { opacity: .4; translate: 0 4px; } }
.suggestions button { display: grid; align-content: start; justify-items: start; grid-template-columns: 1fr auto; gap: 17px 4px;
  color: var(--text-h); font-size: 15px; line-height: 1.65; padding: 18px; border-radius: 16px;
  background: var(--bg);
  border: 1px solid var(--border); --icon: var(--accent); }
.suggestions button:nth-child(2) { --icon: light-dark(#34669e,#90b8f2); }
.suggestions button:nth-child(3) { --icon: var(--gold); }
.symbol { color: var(--icon); background: color-mix(in srgb,var(--icon) 13%,transparent); padding: 8px; border-radius: 10px; display: flex; }
.suggestions button span:nth-child(2) { grid-column: 1 / -1; }
.arrow { grid-row: 1; grid-column: 2; color: var(--muted); align-self: start; }
.suggestions button:hover { border-color: color-mix(in srgb,var(--icon) 55%,var(--border)); color: var(--text-h); translate: 0 -2px; box-shadow: var(--shadow); }
.suggestions button:hover .arrow { color: var(--icon); }
.open, strong { color: var(--accent); }
.answer, .preview { white-space: pre-wrap; }
.answer { color: var(--text-h); font-size: 18px; line-height: 1.8; }
.preferences { color: var(--accent); font-size: 14px; margin-bottom: 8px; }
small, .number { font-size: 13px; padding: 2px 8px; border-radius: 6px; font-weight: 500; }
.sources { margin-top: 22px; font-size: 14px; }
.source-heading, .task-actions, .receipt {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px;
}
.source-heading, .receipt { justify-content: space-between; }
.source-heading h4 { margin: 0; }
.task-actions button, .receipt button { color: var(--accent); }
.task-actions button:hover, .receipt button:hover { text-decoration: underline; }
.receipt { background: var(--tint); color: var(--text-h); margin-top: 10px; padding: 8px 14px; border-radius: 10px; }
.source {
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: start;
  width: 100%; margin-top: 10px; padding: 14px; border-radius: 10px; border: 1px solid var(--border);
}
.source:hover { color: inherit; }
.preview {
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; margin-top: 4px;
}
.preview.expanded { display: block; overflow: visible; -webkit-line-clamp: unset; }
.waiting, [role=alert], .fallback, .coverage { margin-top: 16px; }
.waiting, .coverage { background: var(--tint); padding: 12px; border-radius: 8px; }
.over, [role=alert] { color: light-dark(#a13032, #ffaaaa); }
.fallback { flex-wrap: wrap; font-size: 14px; }
@media (max-width: 1050px) { .qa { width: 90%; } .suggestions button { padding: 14px; } }
@media (max-width: 650px) {
  .qa { margin: 0 auto 26px; }
  header { margin: 24px 0 0; grid-template-columns: minmax(0,1fr) 37%; position: relative; }
  .intro { padding-bottom: 17px; }
  .intro p { display: none; }
  .intro h2 { margin-top: 9px; }
  .date { font-size: 12px; gap: 5px; }
  header :deep(.companion) { width: 64%; left: -6%; }
  .suggestions button { font-size: 14px; }
  header p { font-size: 13px; }
  h2 { font-size: 26px; }
  .focused h2 { font-size: 18px; }
  .focused header { margin-top: 10px; }
  .shortcut, .tools:has(.clear) .upload { display: none; }
  .tools .clear { padding-inline: 3px; }
  .qa .sources { margin-top: 16px; }
  .composer { padding: 15px 12px 12px; border-radius: 17px; }
  textarea { font-size: 16px; min-height: 66px; }
  .tools { gap: 5px; flex-wrap: wrap; font-size: 12px; }
  .tools :deep(.scope) { padding: 7px; gap: 4px; }
  .desk .qa .tools .primary,.secondary { padding: 9px 11px; font-size: 13px; }
  .suggestions { grid-template-columns: 1fr; gap: 9px; }
  .suggestions button { display: flex; gap: 12px; padding: 11px 14px; border-radius: 13px; }
  .arrow { align-self: center; margin-left: auto; }
  .symbol { padding: 7px; }
  .examples { margin-top: 19px; }
  .suggest-heading { margin-bottom: 7px; }
  .result { padding: 15px; }
  .answer { font-size: 16px; }
  .source { grid-template-columns: auto minmax(0, 1fr); gap: 6px 10px; padding: 12px; }
  .open { grid-column: 2; }
}
@media (max-width: 380px) {
  .tools:has(.clear) .spacer + span:not(.over) { display: none; }
}
</style>
