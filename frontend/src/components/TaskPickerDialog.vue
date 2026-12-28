<script setup lang="ts">
import { useWorkspaceApi } from '../composables/useWorkspaceApi'
import { computed, onMounted, ref } from 'vue'
import axios from 'axios'
import type { SelectedSource } from '../sourceSelection'
import { type Task, type TaskDetail, addTaskSources, apiMessage, getTaskDetail, linkedIds, listTasks } from '../taskSources'
import PickerDialog from './PickerDialog.vue'

const props = defineProps<{ token: string; sources: readonly SelectedSource[] }>()
const emit = defineEmits<{ cancel: []; added: [task: Task, count: number] }>()

function reportFailure(e: unknown, fallback: string) {
    error.value = apiMessage(e, fallback)
}
const api = useWorkspaceApi(props.token)
const keyword = ref('')
const tasks = ref<Task[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 5
const loading = ref(false)
const checking = ref(false)
const busy = ref(false)
const error = ref('')
const target = ref<TaskDetail | null>(null)
const selectedId = ref<number | null>(null)
let query = ''
let checkId = 0

// 只在本次窗口内排除重复项，取消或保存失败时不修改资料库。
const excludeLinked = ref(false)
const linked = computed(() => target.value ? linkedIds(target.value) : new Set<number>())
const duplicates = computed(() => props.sources.filter(s => linked.value.has(s.chunk_id)))
const pending = computed(() => props.sources.filter(s => !linked.value.has(s.chunk_id)))
const blocked = computed(() => !target.value || loading.value || checking.value ||
    (duplicates.value.length > 0 && !excludeLinked.value))

async function search(p: number, q = query) {
    if (busy.value || loading.value) return
    checkId++
    selectedId.value = null
    target.value = null
    checking.value = false
    query = q
    page.value = p
    error.value = ''
    loading.value = true
    try {
        const result = await listTasks(api, p, pageSize, q)
        tasks.value = result.items
        total.value = result.total
    } catch (e) {
        tasks.value = []
        total.value = 0
        reportFailure(e, '任务加载失败，请重新搜索')
    } finally {
        loading.value = false
    }
}

async function choose(id: number) {
    const current = ++checkId
    selectedId.value = id
    target.value = null
    checking.value = true
    excludeLinked.value = false
    error.value = ''
    try {
        const detail = await getTaskDetail(api, id)
        if (current === checkId) target.value = detail
    } catch (e) {
        if (current !== checkId) return
        selectedId.value = null
        reportFailure(e, '暂时无法核对来源，请重新选择任务')
    } finally {
        if (current === checkId) checking.value = false
    }
}

async function submit() {
    const task = target.value
    if (!task || busy.value || blocked.value || !pending.value.length) return
    const ids = pending.value.map(s => s.chunk_id)
    busy.value = true
    error.value = ''
    try {
        await addTaskSources(api, task, ids)
        emit('added', task, ids.length)
    } catch (e) {
        if (axios.isAxiosError(e) && e.response?.status === 409) await choose(task.id)
        reportFailure(e, '添加结果未确认，请先核对任务详情')
    } finally {
        busy.value = false
    }
}
onMounted(() => search(1))
</script>

<template>
    <PickerDialog title="添加到已有任务" :busy="busy" :error="error" :count="pending.length"
        :disabled="blocked" @cancel="emit('cancel')" @confirm="submit">
        <template #controls>
            <p>已选择 {{ sources.length }} 个原文片段，请选择一项任务。</p>
            <form @submit.prevent="search(1, keyword.trim())">
                <input v-model="keyword" type="search" aria-label="任务标题关键词"
                    placeholder="输入任务标题关键词" autofocus :disabled="busy" />
                <button :disabled="busy || loading">搜索</button>
                <button type="button" :disabled="busy || loading" @click="keyword = ''; search(1, '')">重置</button>
            </form>
        </template>
        <p v-if="loading" role="status">正在加载任务…</p>
        <template v-else>
            <p v-if="!tasks.length && !error">{{ query ? '没有匹配的任务' : '暂无任务，可先创建新任务' }}</p>
            <label v-for="task in tasks" :key="task.id" class="choice">
                <input type="radio" name="target-task" :checked="task.id === selectedId"
                    :disabled="busy" @change="choose(task.id)" />
                <span>{{ task.title }}<small>{{ task.completed ? '已完成' : '未完成' }} ·
                    {{ task.due_date ? '截止 ' + task.due_date : '无截止日期' }} · #{{ task.id }}</small></span>
            </label>
            <nav v-if="page > 1 || total > pageSize" aria-label="目标任务分页">
                <button :disabled="busy || page === 1" @click="search(page - 1)">上一页</button>
                第 {{ page }} 页，共 {{ total }} 项
                <button :disabled="busy || page * pageSize >= total" @click="search(page + 1)">下一页</button>
            </nav>
            <div v-if="duplicates.length" class="conflict">
                <p>{{ duplicates.length }} 个片段已关联当前任务</p>
                <p v-for="s in duplicates" :key="s.chunk_id" class="muted">《{{ s.document_title }}》第 {{ s.chunk_position }} 段</p>
                <button v-if="pending.length && !excludeLinked" @click="excludeLinked = true">本次排除重复片段</button>
            </div>
        </template>
        <template #summary>
            <span role="status" class="summary" v-if="checking">正在核对来源…</span>
            <span role="status" class="summary" v-else-if="target && duplicates.length">
                {{ !pending.length ? '全部已关联，请选择其他任务' : excludeLinked ? '已排除重复片段' : '请先排除重复片段' }}
            </span>
            <span role="status" class="summary target-name" v-else-if="target">将添加到「{{ target.title }}」</span>
        </template>
    </PickerDialog>
</template>

<style scoped>
.conflict { margin-top: 12px; padding: 12px; border: 1px solid var(--accent-border); border-radius: 8px; }
.conflict button { margin-top: 8px; }
.target-name { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
