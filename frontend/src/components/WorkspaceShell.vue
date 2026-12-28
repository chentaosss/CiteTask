<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { useDocumentBrowser, type DocumentItem } from '../composables/useDocumentBrowser'
import Glyph from './Glyph.vue'

const panels = { qa: '智能问答', documents: '个人资料库', tasks: '我的任务', memories: '回答偏好' }
export type Panel = keyof typeof panels
const panel = defineModel<Panel>({ required: true })
const props = defineProps<{
  username: string
  token: string
  libraryVersion: number
  selected: number
  stats?: { pending: number; completed: number; total: number; completion_rate: number } | null
}>()
defineEmits<{ logout: []; open: [row: DocumentItem]; add: [] }>()
const { rows, total, loading, errorMessage, resetSearch } = useDocumentBrowser(props.token, 4)
watch(() => props.libraryVersion, resetSearch, { immediate: true })

const collapsed = ref(false)
const dark = ref(true)
try { dark.value = localStorage.getItem('workspace-theme') !== 'light' } catch { /* 禁用本地存储 */ }
watch(dark, value => {
  // Teleport 到 body 的资料和任务对话框沿用工作区配色。
  document.documentElement.dataset.workspace = value ? 'dark' : 'light'
}, { immediate: true })
function switchTheme() {
  dark.value = !dark.value
  try { localStorage.setItem('workspace-theme', dark.value ? 'dark' : 'light') } catch { /* 仅本次生效 */ }
}
onBeforeUnmount(() => { delete document.documentElement.dataset.workspace })
</script>

<template>
  <div class="desk" :class="{ collapsed }">
    <aside class="rail">
      <h1 title="课程资料问答与任务管理系统">
        <span class="mark"><Glyph name="book" :size="22" /></span><span>课程工作台</span>
      </h1>
      <nav aria-label="工作区">
        <button v-for="(name, key) in panels" :key="key" type="button" :title="name"
          :aria-label="key === 'documents' && selected ? name + ' (' + selected + ')' : name"
          :aria-current="panel === key ? 'page' : undefined" @click="panel = key">
          <Glyph :name="key" /><span>{{ name }}</span>
          <small v-if="key === 'documents' && selected">{{ selected }}</small>
          <small v-if="key === 'tasks' && stats?.pending">{{ stats.pending }}</small>
        </button>
      </nav>
      <div class="recent">
        <div class="recent-heading">最近资料
          <button class="square" aria-label="快速添加资料" title="新增资料" @click="$emit('add')"><Glyph name="add" :size="17" /></button>
        </div>
        <template v-for="row in rows">
          <button v-if="'id' in row" :key="row.id" class="recent-link" :title="row.title" @click="$emit('open', row)">
            <Glyph name="file" :size="16" /><span>{{ row.title }}</span>
          </button>
        </template>
        <button v-if="errorMessage" class="recent-link" @click="resetSearch">重新加载资料</button>
        <button v-else-if="!loading && !rows.length" class="first-file" @click="$emit('add')">
          <Glyph name="upload" :size="17" />添加第一份资料
        </button>
      </div>
      <button v-if="stats && stats.total" class="summary" @click="panel = 'tasks'">
        <span>任务进度 <b>{{ stats.completed }} / {{ stats.total }}</b></span>
        <i><i :style="{ width: stats.completion_rate + '%' }"></i></i>
      </button>
      <div class="profile account">
        <b class="avatar">{{ [...username][0]?.toUpperCase() }}</b>
        <span :title="username"><strong>{{ username }}</strong></span>
        <button class="square" aria-label="退出登录" title="退出登录" @click="$emit('logout')"><Glyph name="logout" :size="18" /></button>
      </div>
    </aside>
    <section class="workspace">
      <div class="toolbar">
        <button class="square collapse" :aria-label="collapsed ? '展开侧栏' : '收起侧栏'" :title="collapsed ? '展开侧栏' : '收起侧栏'"
          :aria-expanded="!collapsed" @click="collapsed = !collapsed"><Glyph name="sidebar" /></button>
        <span class="mobile-logo"><Glyph name="book" /></span>
        <span class="current">{{ panels[panel] }}</span>
        <span class="local" title="资料检索与模型推理在本机完成"><Glyph name="shield" :size="16" />本地模式</span>
        <button class="square" :aria-label="dark ? '切换浅色模式' : '切换深色模式'" :title="dark ? '切换浅色模式' : '切换深色模式'"
          @click="switchTheme"><Glyph :name="dark ? 'sun' : 'moon'" :size="19" /></button>
      </div>
      <slot :empty="!loading && !errorMessage && total === 0" />
    </section>
  </div>
</template>

<style scoped>
.desk { display: grid; grid-template-columns: var(--rail) minmax(0,1fr); min-height: 100dvh; text-align: left;
  --rail: clamp(215px, 18vw, 258px); background: var(--canvas); color: var(--text); }
.rail { position: sticky; top: 0; height: 100dvh; display: flex; flex-direction: column; padding: 0 16px;
  background: var(--side); border-right: 1px solid var(--border); box-sizing: border-box; z-index: 5; overflow-y: auto; }
.workspace { position: relative; isolation: isolate; min-width: 0; }
.toolbar, h1, .rail button, .profile, .recent-heading, .local { display: flex; align-items: center; }
h1 { font-size: 19px; letter-spacing: .25px; font-weight: 680; gap: 11px; margin: 26px 8px 34px; white-space: nowrap; }
.mark,.avatar,.mobile-logo { display: grid; place-items: center; flex: none; }
.mark { background: linear-gradient(140deg,#a38aff,#7051ee 70%); color: white; width: 35px; height: 35px;
  border-radius: 11px; box-shadow: 0 3px 15px #7654eb3d, inset 0 1px 1px #ffffff5e; }
.rail button,.toolbar button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
nav { display: grid; gap: 6px; }
.rail nav button { padding: 12px 14px; gap: 13px; border-radius: 11px; font-size: 15px; color: var(--label); }
.rail nav button[aria-current] { background: var(--active); color: var(--purple); font-weight: 600; }
nav small { margin-left: auto; font-size: 12px; color: var(--purple); background: var(--active); padding: 0 7px; border-radius: 6px; }
.recent { margin-top: 26px; border-top: 1px solid var(--border); padding: 17px 0 28px; font-size: 13px; }
.recent-heading { justify-content: space-between; padding: 0 5px 7px 13px; color: var(--muted); font-size: 12px; }
.recent .recent-link, .recent .first-file { gap: 10px; padding: 10px 12px; border-radius: 8px; width: 100%; text-align: left; }
.recent-link svg { color: var(--muted); }
.profile span,.recent-link span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.recent .first-file { border: 1px dashed var(--line); justify-content: center; }
.rail .summary { margin: auto 6px 0; padding: 14px 10px; border-radius: 10px; gap: 11px; flex-direction: column; font-size: 13px; }
.summary span { display: flex; width: 100%; justify-content: space-between; }
.summary b { font-weight: 500; color: var(--purple); }
.summary i { display: block; height: 5px; width: 100%; background: var(--border); border-radius: 5px; }
.summary i i { background: linear-gradient(90deg,#8063fb,#b495ff); transition: width .3s; }
.profile { gap: 11px; margin-top: auto; padding: 20px 6px; border-top: 1px solid var(--border); font-size: 14px; }
.summary + .profile { margin-top: 18px; }
.avatar { width: 34px; height: 34px; border-radius: 50%; background: linear-gradient(140deg,#d5caff,#a397ff); color: #392373; font-size: 16px; font-weight: 650; }
.profile span { margin-right: auto; }
.profile strong { font-weight: 550; color: var(--text-h); }
.toolbar { height: 68px; gap: 13px; padding: 0 clamp(16px, 2.6vw, 42px); font-size: 14px; }
.toolbar .square,.rail .square { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 9px; padding: 0; flex: none; }
.rail button:not([aria-current]):hover,.toolbar button:hover { color: var(--text-h); background: var(--hover); }
.current { font-weight: 550; color: var(--label); border-left: 1px solid var(--line); line-height: 17px; padding-left: 17px; }
.local { margin-left: auto; font-size: 13px; gap: 6px; margin-right: 5px; }
.local svg { color: light-dark(#18826f,#6dddc1); }
.mobile-logo { display: none; }
@media (min-width: 761px) {
  .collapsed { --rail: 76px; }
  .collapsed .rail { padding-inline: 12px; }
  .collapsed :is(.recent,.summary,nav span,nav small,.profile span,h1 span+span) { display: none; }
  .collapsed .profile { margin-top: auto; flex-direction: column; }
  .collapsed nav button { justify-content: center; }
}
@media (max-width: 760px) {
  .desk { display: block; padding-bottom: calc(76px + env(safe-area-inset-bottom)); box-sizing: border-box; }
  .rail { display: contents; }
  nav { position: fixed; inset: auto 0 0; padding: 6px 5px calc(6px + env(safe-area-inset-bottom));
    background: var(--side); z-index: 5; border-top: 1px solid var(--border); grid-template-columns: repeat(4,1fr); gap: 2px; }
  .rail nav button { flex-direction: column; gap: 3px; font-size: 12px; padding: 7px 0; position: relative; }
  nav small { position: absolute; left: 62%; top: 2px; padding-inline: 5px; background: var(--side); }
  .rail > :not(nav,.profile),.toolbar .collapse,.avatar,.toolbar .local { display: none; }
  .rail .profile { position: absolute; top: 0; right: 10px; height: 56px; padding: 0; margin: 0; border: 0; z-index: 2; gap: 6px; }
  .profile span { max-width: 21vw; font-size: 13px; }
  .mobile-logo { display: grid; color: var(--purple); }
  .toolbar { height: 56px; gap: 7px; padding-right: calc(21vw + 57px); }
  .toolbar .square:last-child { margin-left: auto; }
  .current { padding: 0; border: none; }
}
</style>
