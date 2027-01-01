<script setup lang="ts">
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import Glyph from './Glyph.vue'
import { nextTick, onMounted, ref } from 'vue'
import SourcePickerDialog from './SourcePickerDialog.vue'
import { type Task, type TaskSource, type TaskDetail, apiMessage, getTaskDetail,
    createTaskWithSources, listTasks, removeTaskSource } from '../taskSources'

import { useSourceSelection } from '../sourceSelection'

//获取共享的来源选择状态
const {
    selectedSources,
    selectedChunkIds,
    consumeSources,
    hasUnavailable,
} = useSourceSelection()

const props = defineProps<{ token: string }>()
const api = useWorkspaceApi(props.token)

const taskTitleInput = ref<HTMLInputElement | null>(null)

function focusCreateTask() {
    taskTitleInput.value?.focus()
}

//响应式数据
const tasks = ref<Task[]>([])
const title = ref('')
const dueDate = ref('')
const page = ref(1)
const pageSize = 8
const total = ref(0)
const loading = ref(false)
const saving = ref(false)
const updatingTaskId = ref<number | null>(null)
const errorMessage = ref('')

const editingTaskId = ref<number | null>(null)
const editInput = ref<HTMLInputElement>()
const editTitle = ref('')
const editDueDate = ref('')

const filterKeyword = ref('')
const filterStatus = ref('')
const activeFilter = ref({q:'',completed:''})

type TaskStats = {
    total: number
    completed: number
    pending: number
    completion_rate: number
}

const stats = ref<TaskStats | null>(null)
defineExpose({ focusCreateTask, saving, refreshTasks, openTaskDetail, stats })
const statsError = ref('')
let latestStatsRequest = 0
let latestListRequest = 0

const picking = ref(false)
const sourceNotice = ref('')

//任务详情弹窗
const taskDialog = ref<HTMLDialogElement | null>(null)

//当前任务详情
const taskDetail = ref<TaskDetail | null>(null)

//任务详情加载错误信息
const detailError = ref('')

//追加或解除来源失败时的提示信息
const sourceError = ref('')

//记录最新的任务详情请求序号
let latestDetailRequest = 0

//关闭任务详情弹窗
function closeTaskDetail() {
    //使之前尚未完成的请求失效
    latestDetailRequest++
    picking.value = false
    sourceNotice.value = ''

    taskDialog.value?.close()

    //清空详情状态
    taskDetail.value = null
    detailError.value = ''
    sourceError.value = ''
}

//定义定位原文事件
const emit = defineEmits<{
    'locate-source': [target: {
        document_id : number
        chunk_id : number
    }]
}>()

//从任务来源定位原文
function locateSource(source:TaskSource) {
    //失效来源禁止定位
    if(!source.available) return

    //关闭任务详情弹窗
    closeTaskDetail()

    //通知父组件定位指定原文片段
    emit('locate-source', {
        document_id:source.document_id,
        chunk_id:source.chunk_id,
    })
}

//打开并加载任务详情
async function openTaskDetail(taskId:number) {
    const box = taskDialog.value

    //弹窗不存在或已经打开时直接返回
    if(!box || box.open) return

    //记录本次请求序号
    const current = ++latestDetailRequest

    //清空上一次的详情数据
    taskDetail.value = null
    detailError.value = ''

    //打开弹窗并回到顶部
    box.showModal()
    box.scrollTop = 0

    try {
        const detail = await getTaskDetail(api, taskId)
        if (current !== latestDetailRequest || !box.open) return
        taskDetail.value = detail
    } catch(error) {
        //忽略已经失效的错误响应
        if(current !== latestDetailRequest || !box.open) return

        //获取后端返回的错误信息
        detailError.value = apiMessage(error, '任务详情加载失败，请关闭后重试')
    }

}


// 写入与再次读取分开处理，避免把刷新失败误报为提交失败。
async function refreshSources(taskId: number, current: number, message: string) {
    if (current !== latestDetailRequest) return
    try {
        const detail = await getTaskDetail(api, taskId)
        if (current !== latestDetailRequest) return
        taskDetail.value = detail
        sourceNotice.value = message
    } catch {
        if (current === latestDetailRequest) {
            detailError.value = message + '，详情刷新失败，请关闭后重新打开'
        }
    }
}

async function afterAdded(count: number) {
    const task = taskDetail.value
    picking.value = false
    if (!task) return
    saving.value = true
    try {
        await refreshSources(task.id, latestDetailRequest, `已添加 ${count} 个来源`)
    } finally {
        saving.value = false
    }
}

async function unlinkSource(source: TaskSource) {
    const task = taskDetail.value
    if (!task || saving.value) return
    const name = `《${source.document_title}》第${source.chunk_position}段`
    if (!window.confirm(`确认解除${name}的关联？原文不会被删除。`)) return

    const current = latestDetailRequest
    saving.value = true
    sourceError.value = ''
    sourceNotice.value = ''
    try {
        await removeTaskSource(api, task.id, source.id)
        await refreshSources(task.id, current, '关联已解除')
    } catch (error) {
        if (current === latestDetailRequest) {
            sourceError.value = apiMessage(error, '解除结果未确认，请重新打开详情核对')
        }
    } finally {
        saving.value = false
    }
}

//显示错误信息
function showError(error: unknown,fallback:string) {
    errorMessage.value = apiMessage(error, fallback)
}

//加载任务列表
async function loadTasks(targetPage: number,filters = activeFilter.value) : Promise<void> {
    const current = ++latestListRequest
    loading.value = true
    errorMessage.value = ''

    try {
        const { items, total: matchCount } = await listTasks(
            api, targetPage, pageSize, filters.q, filters.completed
        )
        if (current !== latestListRequest) return
        const lastPage = Math.max(1,Math.ceil(matchCount / pageSize))
        if(targetPage > lastPage){
            await loadTasks(lastPage,filters)
            return
        }

        tasks.value = items
        total.value = matchCount
        page.value = targetPage
        activeFilter.value = filters
    }catch (error){
        if (current === latestListRequest) showError(error,'任务列表加载失败，请点击刷新重试')
    }finally {
        if (current === latestListRequest) loading.value = false
    }
}

async function loadTaskStats() {
    const requestId = ++latestStatsRequest
    statsError.value = ''

    try {
        const response = await api.get<{data: TaskStats}>('/api/stats/tasks')
        if(requestId === latestStatsRequest){
            stats.value = response.data.data
        }

    }catch {
        if(requestId === latestStatsRequest){
            statsError.value = '任务进度加载失败，请点击刷新重试'
        }
    }
}

async function refreshTasks(targetPage = page.value) {
    await Promise.all([loadTasks(targetPage),loadTaskStats()])
}

//应用筛选条件
function applyFilters() {
    return loadTasks(1,{
        q:filterKeyword.value.trim(),
        completed:filterStatus.value,
    })
}

//清除筛选条件
function clearFilters() {
    filterKeyword.value = ''
    filterStatus.value = ''
    return  applyFilters()
}

//创建任务并关联本次选中的片段
async function createTask() {
    if (saving.value || loading.value || !title.value.trim() || hasUnavailable.value) return

    saving.value = true
    errorMessage.value = ''

    //记录本次提交时已经选中的来源
    const submittedSources = selectedSources.value

    try {
        //将任务信息和来源片段ID一起提交
        await createTaskWithSources(api, title.value, dueDate.value, selectedChunkIds.value)

        //创建成功后清空任务表单
        title.value = ''
        dueDate.value = ''

        //只移除提交时选中、且仍在集合中的来源
        consumeSources(submittedSources)

        //刷新任务列表及任务统计
        await refreshTasks(1)

    } catch(error) {
        //创建失败时保留任务内容和来源选择
        showError(error,'任务创建失败，请重试')

    }finally {
        saving.value = false
    }
}

//更新任务
async function changeTaskStatus(task: Task) {
    saving.value = true
    updatingTaskId.value = task.id
    errorMessage.value = ''

    try {
        await api.put(`/api/tasks/${task.id}`,{
            completed: !task.completed,
        })
        await refreshTasks(page.value)
    }catch (error) {
        showError(error,'任务状态更新失败，请重试')
    }finally {
        updatingTaskId.value = null
        saving.value = false
    }
}

//删除任务
async function deleteTask(task: Task) {
    if(!window.confirm(`确定删除"${task.title}" ？`)){
        return
    }

    saving.value = true
    errorMessage.value = ''

    try {
        await api.delete(`/api/tasks/${task.id}`)

        tasks.value = tasks.value.filter(item => item.id !== task.id)
        total.value = Math.max(0,total.value - 1)

        const lastPage = Math.max(1,Math.ceil(total.value / pageSize))
        page.value = Math.min(page.value,lastPage)
        await refreshTasks(page.value)
    }catch (error) {
        showError(error,'任务删除失败，请重试')
    }finally {
        saving.value = false
    }
}

//编辑任务
function startEditing(task: Task) {
    editingTaskId.value = task.id
    editTitle.value = task.title
    editDueDate.value = task.due_date ?? ''
    nextTick(() => editInput.value?.focus())
    errorMessage.value = ''
}

//取消编辑任务
function cancelTaskEdit() {
    editingTaskId.value = null
    errorMessage.value = ''
}

//保存编辑任务
async function saveTaskEdit() {
    const taskId = editingTaskId.value
    if(taskId === null || loading.value || saving.value){
        return
    }

    saving.value = true
    errorMessage.value = ''

    try{
        await api.put(`/api/tasks/${taskId}`,{
            title: editTitle.value,
            due_date: editDueDate.value || null,
        })
        editingTaskId.value = null
        await refreshTasks(page.value)
    }catch (error) {
        showError(error,'任务更新失败，请重试')
    }finally {
        saving.value = false
    }
}

//初始加载任务列表
onMounted(() => {
    void refreshTasks(1)
})

</script>

<template>
    <section class="tasks">
        <header>
            <h2>我的任务</h2>
            <p>跟踪学习进度，随时回看任务关联的原文。</p>
        </header>
        <section class="progress" aria-labelledby="task-progress-heading">
            <h3 id="task-progress-heading"><Glyph name="tasks" :size="20" />任务进度</h3>
            <p v-if="statsError" role="alert">{{ statsError }}</p>
            <div v-else-if="stats">
                <p aria-live="polite">
                    共{{ stats.total }}条 · 已完成{{ stats.completed }}条 · 未完成{{ stats.pending }}条
                </p>
                <label for="task-completion-rate">完成率{{ stats.completion_rate }}%</label>
                <progress
                id="task-completion-rate"
                :value="stats.completion_rate"
                max="100"
                ></progress>
            </div>
            <p v-else role="status">正在加载任务进度</p>
        </section>

        <!-- 新增任务表单 -->
        <form class="task-form" @submit.prevent="createTask">
            <p>
                <label for="task-title">任务标题</label>

                <input
                    ref="taskTitleInput"
                    id="task-title"
                    placeholder="接下来要完成什么？"
                    v-model.trim="title"
                    required
                    maxlength="200"
                    :disabled="saving"
                />
            </p>

            <p>
                <label for="task-due-date">截止日期（选填）</label>

                <input
                    id="task-due-date"
                    v-model="dueDate"
                    type="date"
                    :disabled="saving"
                />
            </p>

            <!-- 当前选择的任务来源数量 -->
            <p role="status">
                <template v-if="selectedChunkIds.length">
                    <span v-if="hasUnavailable" class="source-alert">请先在资料库移除失效片段，再创建任务</span>
                    <span v-else>已选 {{ selectedChunkIds.length }} 个原文片段，将关联到新任务</span>
                </template>

                <template v-else>
                    无来源，可直接创建任务
                </template>
            </p>

            <!-- 提交任务 -->
            <button type="submit" :disabled="saving || loading || !title || hasUnavailable">
                <Glyph name="add" :size="18" />{{ saving ? '正在保存...' : '新增任务' }}
            </button>
        </form>

        <!-- 编辑任务表单 -->
        <form class="task-form" v-if="editingTaskId !== null" @keydown.esc.prevent="!saving && cancelTaskEdit()" @submit.prevent="saveTaskEdit">
            <h3>编辑任务</h3>
            <p>
                <label for="edit-title">编辑标题</label>
                <input ref="editInput" id="edit-title" v-model.trim="editTitle" required maxlength="200" :disabled="saving"/>
            </p>
            <p>
                <label for="edit-due-date">编辑截止日期（选填）</label>
                <input id="edit-due-date" v-model="editDueDate" type="date" :disabled="saving"/>
            </p>
            <button type="submit" :disabled=" saving || loading || !editTitle">
                {{ saving ? '正在保存...' : '保存修改' }}
            </button>
            <button type="button" :disabled="saving" @click="cancelTaskEdit" >取消编辑</button>
        </form>

        <!-- 筛选任务表单 -->
        <form class="filters" @submit.prevent="applyFilters">
            <label for="filter-keyword">标题关键词</label>
            <input id="filter-keyword" v-model.trim="filterKeyword" type="search" placeholder="搜索任务标题"/>

            <label for="filter-status">完成状态</label>
            <select id="filter-status" v-model="filterStatus">
                <option value="">全部</option>
                <option value="true">已完成</option>
                <option value="false">未完成</option>
            </select>
            <button type="submit" :disabled="loading || saving">筛选</button>
            <button type="button" :disabled="loading || saving" @click="clearFilters">清空筛选</button>
        </form>

        <p v-if="errorMessage" role="alert">{{ errorMessage }}</p>
        <p v-if="loading" role="status">正在加载任务...</p>
        <div v-else-if="!errorMessage && tasks.length === 0" class="empty-state">
            <Glyph name="tasks" :size="32" />
            <strong>{{ activeFilter.q || activeFilter.completed ? '没有匹配的任务' : '暂无任务' }}</strong>
            <button v-if="activeFilter.q || activeFilter.completed" @click="clearFilters">查看全部任务</button>
            <button v-else @click="focusCreateTask">填写第一条任务</button>
        </div>

        <ul v-if="tasks.length" class="task-list">
            <li v-for="task in tasks" :key="task.id" class="task-row">
                <div class="task-info">
                    <strong>{{ task.title }}</strong>
                    <span aria-live="polite" :class="{ done: task.completed }">
                        {{ task.completed ? '已完成' : '未完成' }}
                    </span>
                    <span v-if="task.due_date" class="due"><Glyph name="calendar" :size="14" />截止 {{ task.due_date }}</span>
                </div>
                <div class="row-actions">
                    <button type="button" :disabled="loading || saving" @click="openTaskDetail(task.id)">查看详情</button>
                    <button type="button" class="toggle" :disabled="loading || saving" @click="changeTaskStatus(task)">
                        <Glyph :name="task.completed ? 'reply' : 'check'" :size="16" />
                        <span v-if="updatingTaskId === task.id">正在保存…</span>
                        <span v-else>{{ task.completed ? '恢复未完成' : '标记完成' }}</span>
                    </button>
                    <button type="button" :disabled="loading || saving || editingTaskId !== null" @click="startEditing(task)">
                        <Glyph name="edit" :size="15" />编辑
                    </button>
                    <button type="button" :disabled="loading || saving || editingTaskId === task.id" @click="deleteTask(task)">
                        <Glyph name="trash" :size="15" />删除
                    </button>
                </div>
            </li>
        </ul>

        <nav class="pages" aria-label="任务分页">
        <p>第{{ page }}页，共{{ total }}条任务</p>
        <button type="button" :disabled="loading || saving || page === 1" @click="loadTasks(page - 1)">上一页</button>
        <button type="button" :disabled="loading || saving || page * pageSize >= total" @click="loadTasks(page + 1)">下一页</button>
        <button type="button" :disabled="loading || saving" @click="refreshTasks(page)">刷新</button>
        </nav>

        <!-- 任务详情弹窗 -->
        <dialog ref="taskDialog" class="task-detail" aria-labelledby="task-detail-title" @cancel.prevent="closeTaskDetail">
            <!-- 弹窗标题及关闭按钮-->
            <header>
                <h3 id="task-detail-title">任务详情</h3>

                <button type="button" @click="closeTaskDetail">
                    关闭
                </button>
            </header>

            <!-- 加载失败 -->
            <p v-if="detailError" role="alert">
                {{ detailError }}
            </p>

            <!-- 正在加载 -->
            <p v-else-if="!taskDetail" role="status">
                正在加载任务详情
            </p>

            <!-- 任务详情加载成功 -->
            <template v-else>
                <!-- 任务基本信息 -->
                <strong class="detail-name">{{ taskDetail.title }}</strong>

                <p>
                    状态：{{ taskDetail.completed?'已完成' : '未完成' }}
                </p>

                <p>
                    截止日期：{{ taskDetail.due_date ?? '未设置' }}
                </p>

                <div class="source-actions">
                    <h4>关联来源（{{ taskDetail.sources.length }}）</h4>
                    <button class="primary" type="button" :disabled="saving"
                        @click="sourceNotice = ''; sourceError = ''; picking = true">添加来源</button>
                </div>
                <p v-if="sourceError" role="alert">{{ sourceError }}</p>
                <p v-else-if="sourceNotice" role="status">{{ sourceNotice }}</p>

                <!-- 普通任务 -->
                <p v-if="taskDetail.sources.length === 0">
                    无来源
                </p>
                <ul v-else>
                    <li v-for="source in taskDetail.sources" :key="source.id">
                        <strong>《{{ source.document_title }}》 · 第{{ source.chunk_position }}段</strong>
                        <p v-if="source.available" class="source-preview">{{ source.content_preview }}</p>
                        <p v-else class="source-alert">来源已更新或删除</p>
                        <div class="source-actions">
                            <button v-if="source.available" type="button" :disabled="saving"
                                @click="locateSource(source)">查看原文</button>
                            <button type="button" :disabled="saving" @click="unlinkSource(source)">解除关联</button>
                        </div>
                    </li>
                </ul>
            </template>
        </dialog>
        <SourcePickerDialog v-if="picking && taskDetail" :task="taskDetail" :token="token"
            @cancel="picking = false" @added="afterAdded" @refreshed="taskDetail = $event" />
    </section>
</template>

<style scoped>
.tasks {
    max-width: 860px; padding: 0 5%; margin: 30px auto; font-size: 14px;
    text-align: left; overflow-wrap: anywhere;
}
.tasks h2 { font-weight: 650; margin-bottom: 18px; }
.progress, .progress > div, .task-form, .filters, .pages {
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
}
.progress {
    background: color-mix(in srgb, var(--accent) 7%, var(--bg));
    padding: 14px 18px; border-radius: 12px; color: var(--accent);
}
.progress h3, .task-form h3 { margin: 0; font-size: 16px; }
.progress > div { flex: 1 1 auto; }
.progress p, .pages p { margin-right: auto; color: var(--text); }
.progress progress { accent-color: var(--action); min-width: 0; }
.task-form { align-items: flex-end; margin-block: 20px; }
.task-form h3 { width: 100%; }
.task-form p { flex: 1 1 175px; min-width: 0; }
.task-form p:first-of-type { flex-grow: 3; }
.task-form [role=status] { order: 1; flex-basis: 100%; }
.task-form input { display: block; width: 100%; margin-top: 4px; }
.tasks > form :is(input, button, select), .pages button {
    font: inherit; background: var(--bg); color: var(--text-h); border: 1px solid var(--border);
    min-width: 0; padding: 7px 11px; border-radius: 8px; box-sizing: border-box;
}
.tasks button { cursor: pointer; }
.tasks button:disabled { cursor: default; opacity: .55; }
.tasks button:enabled:hover { border-color: var(--accent); }
.tasks .task-form button[type=submit] { background: var(--action); color: white; }
.filters { padding-top: 18px; border-top: 1px solid var(--border); margin-bottom: 14px; }
.filters input { flex: 1; }
.pages { gap: 6px; }
.tasks > [role=alert] { color: light-dark(#a13032, #ffaaaa); }
@media (max-width: 660px) {
    .filters { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; }
    .filters button[type=submit] { grid-column: 3; grid-row: 1; }
    .progress p, .pages p { flex-basis: 100%; }
    .task-form p { flex-basis: 100%; }
}
.source-actions h4 { margin: 0 auto 0 0; }
.source-preview { color: var(--text); white-space: pre-wrap; font-size: .93rem; }
.task-detail header { z-index: 1; }

.task-list {
    list-style: none;
    padding-inline-start: 0;
}

.task-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    justify-content: space-between;
    overflow-wrap: anywhere;
}

/* 任务详情弹窗 */
.task-detail {
    box-sizing: border-box;
    width: min(680px, 90vw);
    max-height: 75vh;
    overflow-y: auto;
    overflow-wrap: anywhere;
    padding: 0 18px 18px;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--bg);
    color: var(--text-h);
    text-align: left;
}

/* 弹窗背景遮罩 */
.task-detail::backdrop {
    background: rgb(0 0 0 / 40%);
}

/* 固定弹窗顶部标题和关闭按钮 */
.task-detail header {
    position: sticky;
    top: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    background: var(--bg);
}

/* 来源列表 */
.task-detail ul {
    list-style: none;
    padding: 0;
    margin: 0;
}

/* 单条来源 */
.task-detail li {
    border-top: 1px solid var(--border);
    padding-block: 10px;
}

.progress h3, .task-info, .due, .row-actions { display: flex; align-items: center; gap: 8px; }
.task-info { display: grid; grid-template-columns: auto 1fr; gap: 5px 10px; min-width: 0; flex: 1 1 210px; }
.task-info strong { grid-column: 1 / -1; font-size: 16px; }
.task-info [aria-live] { color: var(--gold); background: var(--highlight); padding: 1px 7px; border-radius: 6px; font-size: 12px; }
.task-info .done { color: var(--accent); background: var(--accent-bg); }
.task-info:has(.done) strong { color: var(--muted); text-decoration: line-through; }
.due { color: var(--muted); font-size: 13px; gap: 5px; }
.row-actions { flex-wrap: wrap; }
.task-detail .detail-name { display: block; font-size: 21px; margin-bottom: 10px; }
.task-detail > p:not([role=alert]) { font-size: 14px; color: var(--text); }
.task-detail .source-actions { margin-block: 18px 10px; }
.task-detail li { border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin-top: 10px; }
.task-detail li strong { color: var(--accent); }
.task-detail .source-preview { margin-top: 6px; line-height: 1.8; }
.task-detail li .source-actions { margin-block: 10px 0; }
.task-detail li button:last-child { margin-left: auto; color: var(--danger); border-color: transparent; }
.empty-state button { background: transparent; font: inherit; color: var(--accent); border: none; padding: 8px; }
@media(max-width: 620px) {
    .task-form button[type=submit] { flex: 1; }
    .row-actions { gap: 3px; width: 100%; }
    .task-info { flex-basis: 100%; }
    .row-actions button { flex: 1 0 auto; }
    .task-row .row-actions svg { display: none; }
}
</style>
