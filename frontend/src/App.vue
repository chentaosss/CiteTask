<script setup lang="ts">
import { nextTick, provide, ref, watch } from 'vue'
import { createSourceSelection,sourceSelectionKey} from './sourceSelection.ts'
import { expiredKey } from './composables/useWorkspaceApi'

import AuthPanel from './components/AuthPanel.vue'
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
      <h1>
        <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
          <rect width="32" height="32" rx="9" fill="#6939b5"/>
          <path d="M6 9q5-1 10 2 5-3 10-2v14q-5-1-10 2-5-3-10-2zM16 11v14"
            fill="none" stroke="white" stroke-width="1.8" stroke-linejoin="round"/>
        </svg>
        课程资料问答与任务管理系统
      </h1>
    </header>
    <WorkspaceShell v-if="session" v-model="panel" :token="session.token" v-slot="{ empty }"
      :username="session.user.username" :library-version="libraryVersion" :stats="taskPanel?.stats"
      :selected="selection.selectedSources.value.length" @logout="Logout"
      @open="documentPanel?.openDetail($event)" @add="visitLibrary('add')">

      <QuestionPanel v-show="panel === 'qa'" :token="session.token" :library-version="libraryVersion"
        :suggestions-enabled="suggestionsEnabled"
        :username="session.user.username" :active="panel === 'qa'" :empty="empty"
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
        :task-saving="taskPanel?.saving ?? false"
        @create-task="startTask"
        @changed="libraryVersion++"
        :token="session.token"
      />

    </WorkspaceShell>

    <div v-else class="auth-layout">
      <BookSpirit />
      <AuthPanel :previous-username="previousUsername" :expired="expired"
        @authenticated="enterWorkspace" />
    </div>
  </main>
</template>

<style scoped>
main { --purple: #6939b5; font-size: 16px; line-height: 1.6; }
:global(#app:has(> .auth-page)) { width: 100%; border: 0; }
.auth-page {
  position: relative;
  isolation: isolate;
  min-height: 100svh;
  display: flex;
  flex-direction: column;
  overflow: clip;
  background:
    radial-gradient(ellipse at 70% 85%, #ffe7ee, transparent 48%),
    radial-gradient(ellipse at 5% 30%, #d4d1ff, transparent 58%),
    linear-gradient(140deg, #f4f2ff, #dcedff 53%, #e7ddff 87%);
}
.auth-page .masthead {
  width: min(90%, 1320px);
  margin: 0 auto;
  padding: clamp(18px, 3.8vh, 38px) 0 0;
}
.auth-page h1 { color: #27204a; }
.auth-layout {
  flex: 1;
  width: min(89%, 1190px);
  margin: 0 auto;
  padding: 24px 0 clamp(32px, 9vh, 100px);
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) clamp(330px, 36vw, 416px);
  gap: clamp(20px, 4vw, 62px);
}
@media (min-width: 761px) and (max-height: 750px) {
  .auth-layout { padding-block: 14px 28px; }
  .auth-layout .spirit { max-width: clamp(400px, 90svh, 670px); }
}
@media (max-width: 760px) {
  .auth-page .masthead { justify-content: center; padding: 16px 0 0; }
  .auth-layout {
    width: min(100% - 32px, 416px);
    grid-template-columns: minmax(0, 1fr);
    align-content: center;
    gap: 0;
    padding: 0 0 24px;
  }
  .auth-layout .spirit { width: clamp(152px, 30svh, 258px); }
  .auth-layout:has(#confirmation) .spirit { width: clamp(134px, 100svh - 535px, 258px); }
}
@media (prefers-color-scheme: dark) {
  .auth-page { background: radial-gradient(ellipse at 30% 58%, #604490, transparent 65%), linear-gradient(125deg,#252240,#141930); }
  .auth-page h1 { color: #f2ebff; }
}
.masthead, h1 { display: flex; align-items: center; gap: 12px; }
.masthead {
  padding: 20px 5% 14px;
  justify-content: space-between;
  flex-wrap: wrap;
}
h1 { margin: 0; letter-spacing: 0; font-size: 20px; font-weight: 650; }
h1 svg { flex: none; }

@media (prefers-color-scheme: dark) { main { --purple: #d1afff; } }
@media (max-width: 600px) {
  h1 { font-size: 16px; gap: 8px; }
  .masthead { gap: 8px; padding-block: 14px 0; }
}
</style>
