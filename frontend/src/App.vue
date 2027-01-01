<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { createSourceSelection,sourceSelectionKey} from './sourceSelection.ts'
import { expiredKey } from './composables/useWorkspaceApi'

import AuthPanel from './components/AuthPanel.vue'
import ThemeButton from './components/ThemeButton.vue'
import AuthSky from './components/AuthSky.vue'
import BookSpirit from './components/BookSpirit.vue'
import TaskPanel from './components/TaskPanel.vue'
import DocumentPanel from './components/DocumentPanel.vue'
import QuestionPanel from './components/QuestionPanel.vue'
import MemoryPanel from './components/MemoryPanel.vue'
import WorkspaceShell, { type Panel } from './components/WorkspaceShell.vue'

type User = {
  id: number;
  username: string;
};

const previousUsername = ref('')
const expired = ref(false)
const session = ref<{token:string;user:User} | null>(null);

//资料库组件实例引用
const questionPanel = ref<InstanceType<typeof QuestionPanel> | null>(null)
const documentPanel = ref<InstanceType<typeof DocumentPanel> | null>(null)
const taskPanel = ref<InstanceType<typeof TaskPanel> | null>(null)
const panel = ref<Panel>('qa')
watch(panel, () => window.scrollTo(0, 0))
const libraryVersion = ref(0)
const suggestionsEnabled = ref(true)

function setSuggestions(enabled: boolean) {
  suggestionsEnabled.value = enabled
  if (!session.value) return
  try {
    localStorage.setItem('suggest-memories:' + session.value.user.id, String(enabled))
  } catch { /* 浏览器不允许持久化时仅本次登录生效 */ }
}

async function startTask() {
  panel.value = 'tasks'
  await nextTick()
  taskPanel.value?.focusCreateTask()
}

async function viewTask(id: number) {
  panel.value = 'tasks'
  await nextTick()
  await taskPanel.value?.openTaskDetail(id)
}

async function visitLibrary(action: 'search' | 'add') {
  panel.value = 'documents'
  await nextTick()
  if (action === 'search') documentPanel.value?.focusKeyword()
  else documentPanel.value?.openCreate()
}

function searchShortcut(event: KeyboardEvent) {
  if (!session.value || event.isComposing || event.altKey || event.shiftKey ||
      !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' ||
      document.querySelector('dialog[open]')) return
  event.preventDefault()
  void visitLibrary('search')
}
onMounted(() => window.addEventListener('keydown', searchShortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', searchShortcut))

async function askDocument(title: string) {
  panel.value = 'qa'
  await nextTick()
  questionPanel.value?.insertTitle(title)
}

//创建来源选择状态
const selection = createSourceSelection()

//向所有后代组件提供共享选择状态
provide(sourceSelectionKey,selection)
provide(expiredKey, sessionExpired)

function enterWorkspace(token: string, user: User) {
  selection.clearSources()
  try {
    suggestionsEnabled.value = localStorage.getItem('suggest-memories:' + user.id) !== 'false'
  } catch { suggestionsEnabled.value = true }
  panel.value = 'qa'
  previousUsername.value = user.username
  expired.value = false
  session.value = { token, user }
}

function Logout() {
  //清空当前用户已选择的来源
  selection.clearSources()

  //清空登录状态
  session.value = null;
}

function sessionExpired() {
  Logout()
  expired.value = true
}
</script>

<template>
  <main :class="{ 'auth-page': !session }">
    <AuthSky v-if="!session" />
    <header v-if="!session" class="masthead">
      <h1><img src="/favicon.svg" width="38" height="38" alt="" />CiteTask
        <span>课程资料问答与任务管理系统</span>
      </h1>
      <ThemeButton />
    </header>
    <WorkspaceShell v-if="session" v-model="panel" :token="session.token" v-slot="{ empty, count }"
      :username="session.user.username" :library-version="libraryVersion" :stats="taskPanel?.stats"
      :selected="selection.selectedSources.value.length" @logout="Logout"
      @search="visitLibrary('search')" @open="documentPanel?.openDetail($event)" @add="visitLibrary('add')">

      <QuestionPanel ref="questionPanel" v-show="panel === 'qa'" :token="session.token" :library-version="libraryVersion"
        :suggestions-enabled="suggestionsEnabled"
        :username="session.user.username" :active="panel === 'qa'" :empty="empty" :count="count"
        @locate-source="documentPanel?.openDetail($event)"
        @task-created="taskPanel?.refreshTasks(1)" @view-task="viewTask"
        @library="visitLibrary" @manage-memory="panel = 'memories'" />

      <MemoryPanel v-show="panel === 'memories'" :active="panel === 'memories'"
        :suggestions-enabled="suggestionsEnabled" @update:suggestions-enabled="setSuggestions"
        :token="session.token" />

      <TaskPanel
        v-show="panel === 'tasks'"
        ref="taskPanel"
        :token="session.token"
        @locate-source="documentPanel?.openDetail($event)"
      />

      <DocumentPanel
        v-show="panel === 'documents'"
        ref="documentPanel"
        :can-ask="questionPanel?.canInsert ?? false"
        @ask="askDocument"
        :task-saving="taskPanel?.saving ?? false"
        @create-task="startTask"
        @changed="libraryVersion++"
        :token="session.token"
      />

    </WorkspaceShell>

    <div v-else class="auth-layout">
      <div class="cover">
        <BookSpirit />
        <div class="caption">
          <strong>每个答案，都有出处。</strong>
          <p>从课程资料中找答案，把引用的原文带进任务清单。</p>
        </div>
      </div>
      <AuthPanel :previous-username="previousUsername" :expired="expired"
        @authenticated="enterWorkspace" />
    </div>
  </main>
</template>

<style scoped>
.auth-page {
  position: relative; isolation: isolate; min-height: 100svh;
  display: flex; flex-direction: column; overflow: clip;
  background: radial-gradient(ellipse at 22% 54%, var(--active), transparent 60%), var(--canvas);
}
.masthead, h1 { display: flex; align-items: center; gap: 12px; }
.masthead { justify-content: space-between; width: min(90%, 1340px); margin: 0 auto; padding-top: clamp(16px,4vh,40px); }
h1 { font: bold 28px var(--serif); letter-spacing: -.9px; }
h1 span { font: 14px var(--sans); color: var(--label); letter-spacing: .6px; border-left: 1px solid var(--line); padding-left: 16px; margin-left: 5px; }
.auth-layout {
  flex: 1; width: min(88%, 1140px); margin: 0 auto; display: grid;
  grid-template-columns: minmax(0,1fr) clamp(336px,36vw,436px);
  align-items: center; gap: 6%; padding: 20px 0 clamp(34px,9vh,104px);
}
.cover { text-align: center; }
.cover .spirit { max-width: min(65vh,590px); }
.caption { margin-top: 12px; font-size: 15px; color: var(--label); }
.caption strong { font: bold clamp(25px,2.5vw,36px)/1.5 var(--serif); letter-spacing: 2px; }
.caption p { margin-top: 6px; }
@media(max-width:760px) {
  .masthead { width: min(100% - 36px,420px); padding-top: 12px; }
  h1 { font-size: 24px; gap: 8px; }
  h1 img { width: 32px; height: 32px; }
  h1 span, .caption { display: none; }
  .auth-layout { width: min(100% - 32px,420px); grid-template-columns: minmax(0,1fr); align-content: center; gap: 4px; padding: 0 0 22px; }
  .cover .spirit { width: clamp(136px,32svh,268px); }
  .auth-layout:has(#confirmation) .spirit { width: clamp(94px,100svh - 565px,238px); }
}
</style>
