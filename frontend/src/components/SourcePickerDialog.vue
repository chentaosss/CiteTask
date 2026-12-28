<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import axios from 'axios'
import { createSourceSelection } from '../sourceSelection'
import { useDocumentBrowser, documentHits, sourceFromHit, type SearchHit } from '../composables/useDocumentBrowser'
import { type TaskDetail, addTaskSources, apiMessage, getTaskDetail, linkedIds } from '../taskSources'
import PickerDialog from './PickerDialog.vue'

const props = defineProps<{ token: string; task: TaskDetail }>()
const emit = defineEmits<{ cancel: []; added: [count: number]; refreshed: [task: TaskDetail] }>()
const { api, keyword, active, rows, total, pageSize, loading, errorMessage, load, goTo, resetSearch, getDocument }
    = useDocumentBrowser(props.token, 5)
// 每次打开新建局部集合。禁止从资料库注入选择。
const { selectedSources, selectedChunkIds, selectSource, removeSource, isSelected } = createSourceSelection()
const linked = computed(() => linkedIds(props.task))
const busy = ref(false)
const error = ref('')
const expanded = ref<number | null>(null)
const paragraphs = ref<SearchHit[]>([])
const reading = ref(false)
const readError = ref('')
let readingId = 0
const conflict = computed(() => selectedChunkIds.value.some(id => linked.value.has(id)))

function collapse() {
    readingId++
    expanded.value = null
    paragraphs.value = []
    reading.value = false
    readError.value = ''
}

async function browse(id: number) {
    const alreadyOpen = expanded.value === id
    collapse()
    if (alreadyOpen) return
    expanded.value = id
    const current = readingId
    reading.value = true
    try {
        const doc = await getDocument(id)
        if (current === readingId) paragraphs.value = documentHits(doc)
    } catch (e) {
        if (current === readingId) readError.value = apiMessage(e, '无法读取资料，请收起后重试')
    } finally {
        if (current === readingId) reading.value = false
    }
}

function toggle(hit: SearchHit) {
    if (busy.value || linked.value.has(hit.chunk_id)) return
    if (isSelected(hit.chunk_id)) removeSource(hit.chunk_id)
    else selectSource(sourceFromHit(hit))
    error.value = ''
}

async function submit() {
    if (busy.value || conflict.value || !selectedChunkIds.value.length) return
    busy.value = true
    error.value = ''
    const ids = selectedChunkIds.value
    try {
        await addTaskSources(api, props.task, ids)
        emit('added', ids.length)
    } catch (e) {
        error.value = apiMessage(e, '添加结果未确认，请先核对任务详情')
        if (axios.isAxiosError(e) && e.response?.status === 409) {
            try {
                emit('refreshed', await getTaskDetail(api, props.task.id))
            } catch {
                error.value += '，请关闭后重新打开任务详情'
            }
        }
    } finally {
        busy.value = false
    }
}
onMounted(resetSearch)
</script>

<template>
    <PickerDialog title="添加任务来源" :count="selectedSources.length" :busy="busy" :error="error"
        :disabled="conflict" @cancel="emit('cancel')" @confirm="submit">
        <template #controls>
            <p class="task-name" :title="task.title">当前任务 · {{ task.title }}</p>
            <form @submit.prevent="collapse(); load('documents', keyword.trim(), 1)">
                <input type="search" v-model="keyword" placeholder="输入资料标题或关键词"
                    aria-label="资料标题或关键词" autofocus :disabled="busy" />
                <button :disabled="busy || loading">搜索资料</button>
                <button type="button" :disabled="busy || loading || !keyword.trim()"
                    @click="collapse(); load('search', keyword.trim(), 1)">检索原文</button>
                <button type="button" :disabled="busy || loading" @click="collapse(); resetSearch()">重置</button>
            </form>
            <details v-if="selectedSources.length" class="pending" :open="conflict">
                <summary>查看已选片段（{{ selectedSources.length }}）</summary>
                <div v-for="s in selectedSources" :key="s.chunk_id" class="line">
                    《{{ s.document_title }}》第 {{ s.chunk_position }} 段
                    <small v-if="linked.has(s.chunk_id)">已关联</small>
                    <button :disabled="busy" @click="removeSource(s.chunk_id); error = ''">移除</button>
                </div>
            </details>
        </template>
        <p v-if="loading" role="status">正在加载…</p>
        <p v-else-if="errorMessage" role="alert">{{ errorMessage }}
            <button @click="goTo(active.page)">重试</button>
        </p>
        <template v-else>
            <p class="muted" aria-live="polite">
                {{ active.q ? '“' + active.q + '”' : '全部资料' }} · 共 {{ total }}
                {{ active.mode === 'search' ? '个原文片段' : '份资料' }}
            </p>
            <p v-if="!total">{{ active.q ? '没有匹配结果' : '暂无资料' }}</p>
            <article v-for="row in rows" :key="'chunk_id' in row ? 'c' + row.chunk_id : 'd' + row.id">
                <template v-if="!('chunk_id' in row)">
                    <button class="expand" :aria-expanded="expanded === row.id" :disabled="busy"
                        @click="browse(row.id)">
                        <span>{{ row.title }}</span>
                        <span class="muted">{{ expanded === row.id ? '收起' : '浏览段落' }}</span>
                    </button>
                    <template v-if="expanded === row.id">
                        <p v-if="reading" role="status">正在加载段落…</p>
                        <p v-if="readError" role="alert">{{ readError }}</p>
                    </template>
                </template>
                <label class="choice" v-for="hit in ('chunk_id' in row ? [row] : expanded === row.id ? paragraphs : [])"
                    :key="hit.chunk_id">
                    <input type="checkbox" :checked="linked.has(hit.chunk_id) || isSelected(hit.chunk_id)"
                        :disabled="linked.has(hit.chunk_id) || busy" @change="toggle(hit)" />
                    <span><small>{{ active.mode === 'search' ? '《' + hit.document_title + '》 · ' : '' }}第 {{ hit.position }} 段
                        <strong v-if="linked.has(hit.chunk_id)"> · 已关联</strong>
                    </small>{{ hit.content }}</span>
                </label>
            </article>
            <nav v-if="active.page > 1 || total > pageSize" aria-label="资料选择分页">
                <button :disabled="busy || active.page === 1" @click="collapse(); goTo(active.page - 1)">上一页</button>
                第 {{ active.page }} 页
                <button :disabled="busy || active.page * pageSize >= total" @click="collapse(); goTo(active.page + 1)">下一页</button>
            </nav>
        </template>
        <template #summary>
            <span role="status" class="summary">{{ conflict ? '请移除已关联项' : '已新增选择 ' + selectedSources.length + ' 个片段' }}</span>
        </template>
    </PickerDialog>
</template>

<style scoped>
.task-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
article { padding: 5px 0; border-bottom: 1px solid var(--border); }
.expand { display: flex; justify-content: space-between; gap: 10px; width: 100%; text-align: left; }
.expand[aria-expanded=true] { margin-bottom: 6px; }
.choice + .choice { margin-top: 4px; }
.expand span:last-child { flex-shrink: 0; }
.pending { margin-top: 8px; font-size: .86rem; max-height: 16dvh; overflow: auto; }
.pending summary { cursor: pointer; }
.pending .line { padding: 3px 0; justify-content: space-between; }
</style>
