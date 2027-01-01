<script setup lang="ts">
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import axios from 'axios'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import Glyph from './Glyph.vue'
import MemoryWriter, { type CustomMemory } from './MemoryWriter.vue'

const props = defineProps<{ token: string; active: boolean }>()
const suggestionsEnabled = defineModel<boolean>('suggestionsEnabled', { required: true })
const categories = [
  {
    key: 'answer_order', title: '回答顺序', hint: '选择先列待办，还是先给结论。',
    options: [
      { value: 'tasks_first', label: '先列待办，再给出处', hint: '有明确要求时，先列出需要完成的事。' },
      { value: 'conclusion_first', label: '先给结论，再给出处', hint: '先直接回答问题，再列出依据。' },
    ],
  },
  {
    key: 'answer_detail', title: '详略程度', hint: '选择收起或展开回答的引用原文。',
    options: [
      { value: 'brief', label: '简明回答', hint: '保留回答和出处，点击出处查看原文。' },
      { value: 'expanded', label: '详细说明', hint: '在回答下方展开完整引用段落，便于核对条件和细节。' },
    ],
  },
] as const
type Category = typeof categories[number]
type Memory = {
  id: number
  preference_key: Category['key']
  value: string
  enabled: boolean
  updated_at: string
}
type Editor = { category: Category; row?: Memory; deleting: boolean }
const writer = ref<InstanceType<typeof MemoryWriter>>()
const rows = ref<(Memory | CustomMemory)[]>([])
const customRows = computed(() => rows.value.filter((r): r is CustomMemory => r.preference_key === 'custom'))
const shortcuts = computed(() => rows.value.filter((r): r is Memory => r.preference_key !== 'custom'))
const settings = computed(() => categories.map(category => ({
  category, row: shortcuts.value.find(r => r.preference_key === category.key),
})))
const editor = ref<Editor>()
const dialogTitle = computed(() => {
  const current = editor.value
  if (!current) return ''
  return (current.deleting ? '删除' : current.row ? '编辑' : '设置') + current.category.title
})
const dialog = ref<HTMLDialogElement>()
const choice = ref('')
const busy = ref(false)
const loaded = ref(false)
const notice = ref('')
const error = ref('')
const controller = new AbortController()
const api = useWorkspaceApi(props.token, controller.signal)
const endpoint = '/api/memories'
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
})

function label(category: Category, row: Memory) {
  return category.options.find(option => option.value === row.value)?.label
}

function replace(row: Memory | CustomMemory) {
  rows.value = [row, ...rows.value.filter(item => item.id !== row.id)]
}

function saved(row: CustomMemory) {
  replace(row)
  error.value = ''
  notice.value = row.enabled ? '记忆已保存，下次提问时本地模型会结合问题使用。' : '记忆已保存，仍为停用状态。'
}

function deleted(id: number) {
  rows.value = rows.value.filter(item => item.id !== id)
  error.value = ''
  notice.value = '记忆已删除。'
}

function close() {
  dialog.value?.close()
  editor.value = undefined
  error.value = ''
}

onBeforeUnmount(() => {
  controller.abort()
  dialog.value?.close()
})

async function load() {
  loaded.value = false
  const { data } = await api.get<{ data: { items: (Memory | CustomMemory)[] } }>(endpoint)
  rows.value = data.data.items
  loaded.value = true
}

// 一次只提交一个操作。其他窗口已新增或删除时，以服务端列表为准。
async function run(action: () => Promise<void>, fallback: string) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    await action()
  } catch (e) {
    if (controller.signal.aborted) return
    const response = axios.isAxiosError<{ message: string }>(e) ? e.response : undefined
    if (response?.status === 404 || response?.status === 409) {
      close()
      error.value = response.status === 409
        ? '该偏好已存在，请查看最新设置后再编辑。'
        : '该偏好已不可用，请核对最新设置。'
      try {
        await load()
      } catch {
        error.value = '偏好已变化，重新加载失败，请重试。'
      }
    } else {
      error.value = response?.data?.message || fallback
    }
  } finally {
    busy.value = false
  }
}

function refresh() {
  return run(load, '加载偏好失败，请检查连接后重试。')
}

watch(() => props.active, active => { if (active) void refresh() }, { immediate: true })

async function open(category: Category, row?: Memory, deleting = false) {
  await run(async () => {
    if (row) {
      const { data } = await api.get<{ data: Memory }>(endpoint + '/' + row.id)
      row = data.data
      replace(row)
    }
    if (!props.active || controller.signal.aborted) return
    editor.value = { category, row, deleting }
    choice.value = row?.value ?? ''
  }, '无法读取最新设置，请重试。')
  if (!editor.value) return
  // 等读取完成并解除禁用后再打开，让浏览器能聚焦单选项或删除弹窗的取消按钮。
  await nextTick()
  dialog.value?.showModal()
}

function toggle(category: Category | null, row: Memory | CustomMemory) {
  return run(async () => {
    const { data } = await api.put<{ data: Memory | CustomMemory }>(endpoint + '/' + row.id, { enabled: !row.enabled })
    replace(data.data)
    notice.value = (category?.title ?? '记忆') + (data.data.enabled ? '已启用。' : '已停用，原设置已保留。')
  }, '未能确认启用状态，请刷新核对。')
}

function submit() {
  const current = editor.value
  if (!current || (!current.deleting && !choice.value)) return
  const { category, row, deleting } = current
  return run(async () => {
    if (deleting && row) {
      await api.delete(endpoint + '/' + row.id)
      rows.value = rows.value.filter(item => item.id !== row.id)
      notice.value = category.title + '已删除。'
    } else {
      // 编辑时只改值，保留服务端当前启用状态。
      const { data } = row
        ? await api.put<{ data: Memory }>(endpoint + '/' + row.id, { value: choice.value })
        : await api.post<{ data: Memory }>(endpoint, { preference_key: category.key, value: choice.value })
      replace(data.data)
      notice.value = category.title + (data.data.enabled ? '已保存。' : '已保存，仍为停用状态。')
    }
    close()
  }, '未能确认操作结果，请取消后刷新核对。')
}
</script>

<template>
  <section class="memories" aria-labelledby="memory-title">
    <header>
      <div>
        <h2 id="memory-title">回答偏好</h2>
        <p>告诉我你喜欢怎样的回答。只记住你确认保存的内容。</p>
      </div>
      <svg class="sliders" viewBox="0 0 140 84" fill="none" aria-hidden="true">
        <g stroke="var(--accent)" stroke-width="2" stroke-linecap="round">
          <rect x="26" y="14" width="92" height="63" rx="11" fill="var(--active)"/>
          <rect x="19" y="7" width="92" height="63" rx="11" fill="var(--accent-bg)"/>
          <path d="M34 24h62M34 39h62M34 54h62"/>
          <g fill="white"><circle cx="48" cy="24" r="5"/><circle cx="66" cy="54" r="5"/></g>
          <circle cx="82" cy="39" r="5" fill="#f0bc78"/>
          <path d="M6 48v10M1 53h10M125 8v12m-6-6h12"/>
        </g>
      </svg>
    </header>
    <label class="suggest-setting">
      <span><strong>主动记忆建议</strong>
        <span>本地模型会从你的提问中找出长期偏好，确认后才保存。开关仅对当前浏览器中的此账号生效。</span>
      </span>
      <input type="checkbox" v-model="suggestionsEnabled" aria-label="主动记忆建议" />
    </label>
    <div class="custom-head">
      <h3>自定义记忆 <small v-if="loaded">{{ customRows.length }} / 10</small></h3>
      <button class="add" :disabled="busy || !loaded || customRows.length >= 10" @click="writer?.open()">
        <Glyph name="add" :size="17" />添加记忆
      </button>
    </div>
    <div v-if="loaded && !customRows.length" class="starter">
      <p>还没有自定义记忆。选一个例子开始编辑，或在智能问答中输入「记住……」。</p>
      <div class="samples">
        <button v-for="sample in ['以后叫我小林', '讲新概念时用生活中的例子帮我理解', '答完后出一道自测题', '提醒我提交前核对原文']"
          :key="sample" :disabled="busy" @click="writer?.open(sample)">{{ sample }}<Glyph name="enter" :size="14" /></button>
      </div>
    </div>
    <article v-for="(row, i) in customRows" :key="row.id" class="custom" :aria-label="'自定义记忆 ' + (i+1)">
      <div class="info">
        <p :class="{ muted: !row.enabled }">{{ row.value }}</p>
        <time :datetime="row.updated_at">{{ row.effect }} · 更新于 {{ dateFormat.format(new Date(row.updated_at)) }}</time>
      </div>
      <div class="actions">
        <button role="switch" :aria-checked="row.enabled" :aria-label="'启用自定义记忆 ' + (i+1)"
          :disabled="busy" @click="toggle(null, row)">
          <span class="track"></span>{{ row.enabled ? '已启用' : '已停用' }}
        </button>
        <button :disabled="busy" @click="writer?.open(row.value, row)">编辑</button>
        <button class="danger" :disabled="busy" @click="writer?.open(row.value, row, true)">删除</button>
      </div>
    </article>
    <p class="policy">本地模型会结合问题选择记忆。若记忆与快捷设置冲突，优先使用快捷设置。</p>
    <MemoryWriter ref="writer" :token="token" @saved="saved" @deleted="deleted" @stale="refresh" />
    <div class="bar">
      <h3>快捷设置</h3>
      <span>{{ loaded ? (shortcuts.length ? '已保存 ' + shortcuts.length + ' 项偏好' : '尚未保存偏好') : '我的设置' }}</span>
      <button :disabled="busy" @click="refresh"><Glyph name="refresh" :size="15" />刷新</button>
    </div>
    <p v-if="!loaded && busy" role="status">正在加载偏好…</p>
    <template v-if="loaded">
      <article v-for="{ category, row } in settings" :key="category.key" :aria-label="category.title">
        <div class="icon">
          <svg viewBox="0 0 24 24" width="22" height="22" stroke="currentColor" stroke-width="1.8"
            fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path v-if="category.key === 'answer_order'" d="M5 4v16m-3-3 3 3 3-3M11 5h10M11 12h7M11 19h4"/>
            <path v-else d="M4 5h16M4 10h12M4 15h16M4 20h8"/>
          </svg>
        </div>
        <div class="info">
          <h3>{{ category.title }}</h3>
          <p>{{ row ? label(category, row) : category.hint }}</p>
          <time v-if="row" :datetime="row.updated_at">更新于 {{ dateFormat.format(new Date(row.updated_at)) }}</time>
        </div>
        <div class="actions">
          <template v-if="row">
            <button role="switch" :aria-checked="row.enabled" :aria-label="'启用' + category.title"
              :disabled="busy" @click="toggle(category, row)">
              <span class="track"></span>{{ row.enabled ? '已启用' : '已停用' }}
            </button>
            <button :disabled="busy" @click="open(category, row)">编辑</button>
            <button class="danger" :disabled="busy" @click="open(category, row, true)">删除</button>
          </template>
          <button v-else class="set" :disabled="busy" :aria-label="'设置' + category.title"
            @click="open(category)"><span aria-hidden="true">＋</span> 设置</button>
        </div>
      </article>
    </template>
    <p v-if="error && !editor" role="alert">{{ error }}</p>
    <p v-else-if="loaded && !editor" role="status">{{ busy ? '正在处理…' : notice }}</p>
    <p class="note">设置从下次提问起生效。偏好只影响回答的呈现，事实和引用以资料原文为准。</p>

    <dialog ref="dialog" :aria-label="dialogTitle" @cancel.prevent="!busy && close()">
      <form v-if="editor" @submit.prevent="submit">
        <h3>{{ dialogTitle }}</h3>
        <p v-if="editor.deleting && editor.row">
          确定删除“{{ label(editor.category, editor.row) }}”吗？删除后无法恢复。如需保留设置，可以选择停用。
        </p>
        <template v-else>
          <label v-for="option in editor.category.options" :key="option.value" :class="{ chosen: choice === option.value }">
            <input type="radio" name="preference" v-model="choice" :value="option.value" :disabled="busy" />
            <span><strong>{{ option.label }}</strong>{{ option.hint }}</span>
          </label>
          <p v-if="!editor.row">确认保存后将启用这项偏好。</p>
          <p v-else-if="!editor.row.enabled">这项偏好已停用，修改后仍将保持停用。</p>
        </template>
        <p v-if="error" role="alert">{{ error }}</p>
        <footer>
          <button type="button" :disabled="busy" @click="close">取消</button>
          <button type="submit" :class="editor.deleting ? 'remove' : 'save'"
            :disabled="busy || (!editor.deleting && !choice)">
            {{ busy ? '正在提交…' : editor.deleting ? '确认删除' : '确认保存' }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.memories {
  --tint: color-mix(in srgb, var(--accent) 8%, var(--bg));
  --danger: light-dark(#ac303d, #ffa6ad);
  max-width: 760px; margin: 38px auto; padding: 0 5%; text-align: left;
}
header, .bar, article, .actions, footer, button, label { display: flex; align-items: center; }
header, .bar { justify-content: space-between; gap: 14px; }
.sliders { width: 136px; flex: none; }
h2 { font-size: 29px; font-weight: 650; }
h3 { font-size: 18px; margin: 0 0 4px; color: var(--text-h); font-weight: 600; }
.bar { margin-top: 22px; font-size: 14px; border-bottom: 1px solid var(--border); }
.bar h3 { margin: 0 auto 0 0; }
.custom-head, .samples { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.custom-head { margin: 26px 0 12px; justify-content: space-between; }
.custom-head h3 { margin: 0; }
.memories .suggest-setting { gap: 16px; justify-content: space-between; background: var(--bg); border-radius: 14px; padding: 15px 18px; }
.suggest-setting strong { margin-bottom: 4px; }
.suggest-setting span span { font-size: 13px; }
.suggest-setting input { appearance: none; width: 39px; height: 23px; border-radius: 16px; background: var(--muted); padding: 3px; cursor: pointer; }
.suggest-setting input:checked { background: var(--action); }
.suggest-setting input::before { content: ''; display: block; width: 17px; height: 17px; background: white; border-radius: 50%; transition: transform .16s; }
.suggest-setting input:checked::before { transform: translateX(16px); }
small { font: 14px var(--sans); color: var(--text); margin-left: 4px; }
.starter { background: var(--tint); padding: 18px; border-radius: 14px; font-size: 15px; }
.samples { margin-top: 12px; gap: 8px; }
.samples button:hover { border-color: var(--accent); }
.samples button { text-align: left; border: 1px solid var(--border); background: var(--bg); padding: 6px 11px; border-radius: 16px; }
.custom-head .add { background: var(--action); color: white; padding: 9px 14px; }
.custom-head .add:hover:not(:disabled) { background: var(--action); }
.custom { padding: 15px 0; }
.custom .info { min-width: 0; }
.custom p { color: var(--text-h); white-space: pre-wrap; overflow-wrap: anywhere; }
.custom .muted { color: var(--text); }
.policy { margin-top: 10px; font-size: 13px; line-height: 1.65; }
article { gap: 16px; padding: 24px 0; border-bottom: 1px solid var(--border); }
.icon { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 12px;
  background: var(--tint); color: var(--accent); align-self: flex-start; }
.info { flex: 1; font-size: 15px; }
time { display: block; margin-top: 4px; font-size: 13px; font-variant-numeric: tabular-nums; }
.actions, footer { gap: 12px; }
button { background: none; border: 0; border-radius: 8px; color: var(--accent); cursor: pointer;
  font: inherit; font-size: 14px; padding: 9px 6px; gap: 6px; font-weight: 550; }
button:hover:not(:disabled), .set, .note, .chosen { background: var(--tint); }
button:disabled { opacity: .55; cursor: not-allowed; }
.set { padding-inline: 16px; }
.set:hover:not(:disabled) { box-shadow: inset 0 0 0 1px currentColor; }
.danger, [role=alert] { color: var(--danger); }
[role=switch] { margin-right: 10px; }
[aria-checked=false] { color: var(--text); }
.track { display: flex; align-items: center; padding: 3px; background: var(--muted); width: 30px; border-radius: 16px; }
.track::before { content: ''; width: 15px; height: 15px; background: white; border-radius: 50%; }
[aria-checked=true] .track { background: var(--action); justify-content: flex-end; }
[role=status], [role=alert], .note, dialog { font-size: 14px; }
[role=status] { color: var(--accent); min-height: 1.6em; }
[role=status], [role=alert] { margin-top: 12px; }
.note { margin-top: 14px; padding: 13px 16px; border-radius: 10px; }
dialog { box-sizing: border-box; width: min(448px, 92vw); border: 1px solid var(--border); border-radius: 18px;
  background: var(--bg); color: var(--text); padding: 24px; box-shadow: var(--shadow); }
dialog::backdrop { background: rgb(20 12 35 / 38%); }
dialog h3 { margin-bottom: 18px; font-size: 21px; }
label { gap: 12px; padding: 13px; border: 1px solid var(--border); border-radius: 10px; margin-bottom: 12px; cursor: pointer; }
.chosen { border-color: var(--accent); }
strong { display: block; font-size: 16px; font-weight: 600; color: var(--text-h); }
input { margin: 0; accent-color: var(--action); width: 17px; height: 17px; flex: none; }
footer { justify-content: flex-end; margin-top: 20px; }
footer button { padding-inline: 16px; }
.save, .save:hover:not(:disabled) { background: var(--action); color: white; }
.remove, .remove:hover:not(:disabled) { background: #aa2e3b; color: white; }
@media (max-width: 600px) {
  .custom .info { flex-basis: 100%; }
  .bar { gap: 8px; }
  .custom-head .add { padding-inline: 10px; }
  .memories { margin: 24px auto; }
  .sliders { display: none; }
  header p, .info { font-size: 14px; }
  h2 { font-size: 23px; }
  .bar { margin-top: 14px; }
  article { flex-wrap: wrap; gap: 10px; padding: 18px 0; }
  .info { flex-basis: 0; }
  .icon { width: 36px; height: 36px; }
  .actions:has([role=switch]) { width: 100%; }
  [role=switch] { margin-right: auto; padding-left: 0; }
  .set { padding-inline: 8px; }
  dialog { padding: 20px; }
}
@media(min-width: 960px) {
  .samples { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); }
  .samples button { justify-content: space-between; padding: 11px 14px; }
}
</style>
