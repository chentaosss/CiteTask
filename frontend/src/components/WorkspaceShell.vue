<script setup lang="ts">
import { ref, watch } from 'vue'
import { useDocumentBrowser, type DocumentItem } from '../composables/useDocumentBrowser'
import ThemeButton from './ThemeButton.vue'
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
defineEmits<{ logout: []; open: [row: DocumentItem]; add: []; search: [] }>()
const { rows, total, loading, errorMessage, resetSearch } = useDocumentBrowser(props.token, 4)
watch(() => props.libraryVersion, resetSearch, { immediate: true })

const collapsed = ref(false)
</script>

<template>
  <div class="desk" :class="{ collapsed }">
    <aside class="rail">
      <h1 title="课程资料问答与任务管理系统">
        <img src="/favicon.svg" width="36" height="36" alt="" /><span>CiteTask</span>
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
        <span><Glyph name="tasks" :size="16" />任务进度 <b>{{ stats.completed }} / {{ stats.total }}</b></span>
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
        <img class="mobile-logo" src="/favicon.svg" alt="" width="29" height="29" />
        <span class="crumb">个人工作区 <Glyph name="right" :size="13" /></span>
        <span class="current">{{ panels[panel] }}</span>
        <button class="find" aria-label="查找资料" aria-keyshortcuts="Control+k Meta+k" @click="$emit('search')">
          <Glyph name="search" :size="17" />查找资料 <kbd>Ctrl K</kbd>
        </button>
        <span class="local" title="资料检索与模型推理在本机完成"><Glyph name="shield" :size="16" />本地模式</span>
        <ThemeButton />
      </div>
      <slot :count="loading || errorMessage ? undefined : total" :empty="!loading && !errorMessage && total === 0" />
    </section>
  </div>
</template>

<style scoped>
.desk { display: grid; grid-template-columns: var(--rail) minmax(0,1fr); min-height: 100dvh; text-align: left;
  --rail: clamp(220px, 19vw, 270px); background: var(--canvas); color: var(--text); }
.rail { position: sticky; top: 0; height: 100dvh; display: flex; flex-direction: column; padding: 0 16px;
  background: var(--side); border-right: 1px solid var(--border); box-sizing: border-box; z-index: 5; overflow-y: auto; }
.workspace { position: relative; isolation: isolate; min-width: 0; }
.toolbar, h1, .rail button, .profile, .recent-heading, .local { display: flex; align-items: center; }
h1 { font: bold 27px var(--serif); letter-spacing: -.9px; gap: 11px; margin: 26px 8px 36px; }
.avatar { display: grid; place-items: center; flex: none; }
.rail button,.toolbar .square { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
nav { display: grid; gap: 6px; }
.rail nav button { padding: 11px 14px; gap: 13px; border-radius: 11px; font-size: 15px; color: var(--label); }
.rail nav button[aria-current] { background: var(--active); color: var(--accent); font-weight: 600; }
nav small { margin-left: auto; font-size: 12px; color: var(--accent); background: var(--bg); padding: 0 7px; border-radius: 6px; }
.recent { margin-top: 26px; border-top: 1px solid var(--border); padding: 17px 0 28px; font-size: 14px; }
.recent-heading { justify-content: space-between; padding: 0 5px 7px 13px; color: var(--muted); font-size: 12px; }
.recent .recent-link, .recent .first-file { gap: 10px; padding: 10px 12px; border-radius: 8px; width: 100%; text-align: left; }
.recent-link svg { color: var(--muted); }
.profile span,.recent-link span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.recent .first-file { border: 1px dashed var(--line); justify-content: center; }
.rail .summary { margin: auto 3px 0; padding: 16px; border: 1px solid var(--border); background: var(--bg); border-radius: 10px; gap: 11px; flex-direction: column; font-size: 13px; }
.summary span { display: flex; width: 100%; align-items: center; gap: 7px; }
.summary b { margin-left: auto; font-weight: 500; color: var(--accent); }
.summary i { display: block; height: 5px; width: 100%; background: var(--border); border-radius: 5px; }
.summary i i { background: var(--accent); transition: width .3s; }
.profile { gap: 11px; margin-top: auto; padding: 20px 6px; border-top: 1px solid var(--border); font-size: 14px; }
.summary + .profile { margin-top: 18px; }
.avatar { width: 34px; height: 34px; border-radius: 50%; background: var(--highlight); border: 1px solid var(--line); color: var(--gold); font-size: 16px; font-weight: 650; }
.profile span { margin-right: auto; }
.profile strong { font-weight: 550; color: var(--text-h); }
.toolbar { height: 68px; gap: 13px; padding: 0 clamp(16px, 2.6vw, 42px); font-size: 14px; }
.toolbar .square,.rail .square { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 9px; padding: 0; flex: none; }
.rail button:not([aria-current]):hover,.toolbar .square:hover { color: var(--text-h); background: var(--hover); }
.crumb { display: flex; align-items: center; gap: 12px; color: var(--muted); }
.current { font-weight: 600; color: var(--text-h); }
.toolbar { border-bottom: 1px solid var(--border); }
.local { font-size: 13px; gap: 6px; margin-right: 5px; }
.toolbar .find { margin-left: auto; display: flex; align-items: center; gap: 7px; border: 1px solid var(--border);
  color: var(--muted); background: var(--bg); border-radius: 9px; font: 13px var(--sans); padding: 6px 9px; }
.find:hover { color: var(--accent); border-color: var(--line); }
kbd { font-size: 11px; margin-left: 12px; }
.local svg { color: var(--accent); }
.mobile-logo { display: none; }
@media (min-width:761px) and (max-width:960px) {
  .crumb, .local, .find kbd { display: none; }
}
@media (min-width: 761px) {
  .collapsed { --rail: 76px; }
  .collapsed .rail { padding-inline: 12px; }
  .collapsed :is(.recent,.summary,nav span,nav small,.profile span,h1 span) { display: none; }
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
  .rail > :not(nav,.profile),.toolbar .collapse,.avatar,.toolbar .local,.toolbar .find,.crumb { display: none; }
  .rail .profile { position: absolute; top: 0; right: 10px; height: 56px; padding: 0; margin: 0; border: 0; z-index: 2; gap: 6px; }
  .profile span { max-width: 21vw; font-size: 13px; }
  .mobile-logo { display: block; }
  .toolbar { padding-left: 14px; height: 56px; gap: 7px; padding-right: calc(21vw + 57px); }
  .toolbar :deep(.theme) { margin-left: auto; }
  .current { padding: 0; border: none; }
}
</style>
