<script setup lang="ts">

import { nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { estimateChunks, fileTypes, readDocument } from '../documentImport'
import axios from 'axios'
import { useSourceSelection,type SelectedSource } from '../sourceSelection'

import TaskPickerDialog from './TaskPickerDialog.vue'
import Glyph from './Glyph.vue'
import { sourceFromHit, useDocumentBrowser, type DocumentDetail, type DocumentItem, type SearchHit } from '../composables/useDocumentBrowser'
import type { Task } from '../taskSources'

type ChunkTarget = Pick<SearchHit, 'document_id' | 'chunk_id'>

//接受父组件传递的令牌
const props = defineProps<{ token: string; taskSaving: boolean; canAsk: boolean }>()
const emit = defineEmits<{ 'create-task': []; changed: []; ask: [title: string] }>()
const keywordInput = ref<HTMLInputElement>()

function focusKeyword() {
    keywordInput.value?.focus()
    keywordInput.value?.select()
}

//获取共享的来源选择状态
const {
    selectedSources,
    isSelected,
    selectSource,
    removeSource,
    clearSources,
    consumeSources,
    syncDocument,
    hasUnavailable,
} = useSourceSelection()

const {
    api, keyword, active, pageSize, rows, total, loading, errorMessage, load, goTo, resetSearch, getDocument,
} = useDocumentBrowser(props.token, 6)

const targetSources = shallowRef<readonly SelectedSource[] | null>(null)

function addedToTask(task: Task, count: number) {
    if (!targetSources.value) return
    consumeSources(targetSources.value)
    targetSources.value = null
    saveMessage.value = `已向任务「${task.title}」添加 ${count} 个来源。`
}

//资料详情弹窗
const dialog = ref<HTMLDialogElement | null>(null)

//当前查看的资料
const detail = ref<DocumentDetail | null>(null)

//当前需要高亮的片段ID
const hitId = ref<number | null>(null)

//详情加载错误信息
const detailError = ref('')

//资料变化提示
const notice = ref('')

//详情请求序号
let requestId = 0

//新增资料弹窗
const editor = ref<HTMLDialogElement | null>(null)

//资料标题
const draftTitle = ref('')

//资料正文
const draftBody = ref('')

//是否正在保存
const saving = ref(false)

//保存失败提示
const saveError = ref('')

const fileInput = ref<HTMLInputElement>()
const importing = ref(false)
const dragging = ref(false)
const imported = ref<{ name: string; title: string; warning: string }>()
let controller: AbortController | undefined

function clearImport() {
    controller?.abort()
    controller = undefined
    dragging.value = false
    importing.value = false
    imported.value = undefined
}
onUnmounted(clearImport)

async function importFiles(files: FileList | null) {
    dragging.value = false
    if (editingId.value !== null || importing.value || saving.value || !files?.length) return
    const file = files[0]!
    const multiple = files.length > 1
    if (fileInput.value) fileInput.value.value = ''
    if (multiple) {
        saveError.value = '一次只能导入一份资料，请选择一个文件。'
        return
    }
    saveError.value = ''
    importing.value = true
    controller = new AbortController()
    const { signal } = controller
    try {
        const result = await readDocument(file, signal)
        if (signal.aborted) return
        if (draftBody.value.trim() && !window.confirm('导入将替换当前正文，是否继续？')) return
        if (!draftTitle.value.trim() || draftTitle.value === imported.value?.title) {
            draftTitle.value = result.title
        }
        draftBody.value = result.body
        imported.value = { name: file.name, title: result.title, warning: result.warning }
    } catch (error) {
        if (!signal.aborted) {
            saveError.value = error instanceof Error ? error.message : '读取文件失败，请重新选择。'
        }
    } finally {
        if (!signal.aborted) importing.value = false
    }
}

//保存成功提示
const saveMessage = ref('')
watch(active, () => { saveMessage.value = '' })

//当前正在编辑的资料ID，null表示新增
const editingId = ref<number | null>(null)

//是否正在删除资料
const deleting = ref(false)

//删除失败提示
const deleteError = ref('')

//两个入口共用同一套选择逻辑
function toggleSource(source: SelectedSource) {

    //已经选择时，取消选择
    if(isSelected(source.chunk_id)) {
        removeSource(source.chunk_id)
        return
    }

    //尚未选择时，加入共享选择集合
    selectSource(source)
}

//从资料详情选择片段
function toggleDetailChunk(chunk: DocumentDetail['chunks'][number]) {
    const doc = detail.value

    // 资料不存在或正在删除时禁止操作
    if (!doc || deleting.value) return

    toggleSource({
        chunk_id: chunk.id,
        document_id: doc.id,
        document_title: doc.title,
        chunk_position: chunk.position,
    })
}

//从原文检索结果选择片段
function toggleSearchHit(hit: SearchHit) {
    toggleSource(sourceFromHit(hit))
}

//打开新增资料弹窗
function openCreate() {
    //切换到新增模式
    editingId.value = null

    draftTitle.value = ''
    draftBody.value = ''

    saveError.value = ''
    saveMessage.value = ''

    editor.value?.showModal()

}

//打开编辑资料弹窗
function openEdit() {
    //获取当前正在查看的资料
    const doc = detail.value

    if(!doc) return

    //切换到编辑模式
    editingId.value = doc.id

    //回填原有标题和正文
    draftTitle.value = doc.title
    draftBody.value = doc.body

    //清空旧提示
    saveError.value = ''
    saveMessage.value = ''

    //关闭详情弹窗
    dialog.value?.close()

    //打开编辑弹窗
    editor.value?.showModal()

}
//关闭新增资料弹窗
function closeEditor() {
    if(!saving.value) {
        clearImport()
        editor.value?.close()
    }
}

//保存新增或编辑的资料
async function saveDocument() {
    //防止重复提交
    if(saving.value || loading.value || importing.value) return

    //获取正在编辑的资料ID
    const id = editingId.value

    //获取标题和正文
    const title = draftTitle.value.trim()
    const body = draftBody.value

    //校验标题
    if(!title || [...title].length > 200) {
        saveError.value = '资料标题为1到200个字符'
        return
    }

    //校验正文
    if(!body.trim()) {
        saveError.value = '资料正文不能为空'
        return
    }

    //记录后端返回的段落数量
    let count: number

    saving.value = true
    saveError.value = ''

    try {
        const response = await api.request<{
            data: {
                id: number
                chunk_count: number
                chunks_replaced?: boolean
            }
        }>({
            //根据ID决定请求方式
            method: id === null ? 'POST' : 'PUT',

            //根据ID决定请求地址
            url: id === null ? '/api/documents' : '/api/documents/' + id,

            //提交资料内容
            data: {
                title,
                body
            }
        })
        //获取段落数量
        count = response.data.data.chunk_count
        if (id !== null) {
            syncDocument(id, title, () => !response.data.data.chunks_replaced)
        }

    } catch(error) {
        saveError.value = '未能确认保存结果，请先检查资料列表'

        if(axios.isAxiosError<{message: string}>(error)) {
            saveError.value =
                error.response?.data?.message || saveError.value
        }

        return
    } finally {
        saving.value = false
    }

    //关闭弹窗
    closeEditor()
    emit('changed')

    //重新加载全部资料第一页
    await resetSearch()

    //根据操作类型显示成功提示
    const action = id === null ? '已保存' : '已更新'
    saveMessage.value = action + '《' + title + '》，共' + count + '段。'
}

//删除当前查看的整份资料
async function deleteDocument() {
    //获取当前资料和详情弹窗
    const doc = detail.value
    const box = dialog.value

    //避免无效操作及重复删除
    if(!doc || !box?.open || deleting.value) return

    //删除前二次确认
    const confirmed = window.confirm(
        '确定删除《' + doc.title + '》吗？\n' +
        '整份资料及全部' + doc.chunk_count +
        ' 个原文片段都会被删除，无法撤销。'
    )

    //用户取消删除
    if(!confirmed) return

    //进入删除状态
    deleting.value = true
    deleteError.value = ''

    //记录操作结果
    let message : string

    try {
        //发送删除请求
        await api.delete('/api/documents/' + doc.id)

        //删除成功
        message = '已删除《' + doc.title + '》。'

    } catch(error) {
        //资料已经不存在或无法访问
        if(axios.isAxiosError(error) && error.response?.status === 404) {
            message = '《' + doc.title + '》不存在或不可访问。'
        }
        else{
            //其他删除错误
            deleteError.value = '未能确认删除结果，请关闭详情并刷新列表核对。'

            if(axios.isAxiosError<{message:string}>(error)) {
                deleteError.value = error.response?.data?.message || deleteError.value
            }

            return
        }
    } finally {
        //恢复删除状态
        deleting.value = false
    }

    //关闭详情弹窗
    syncDocument(doc.id, doc.title, () => false)
    box.close()
    emit('changed')

    //清空原有详情及高亮状态
    detail.value = null
    hitId.value = null

    //重新加载全部资料第一页
    await resetSearch()

    //显示操作结果
    saveMessage.value = message
}

function jumpToHit() {
    const box = dialog.value
    const hit = box?.querySelector<HTMLElement>('.hit')
    if (!box || !hit) return
    const header = box.querySelector('header')?.offsetHeight ?? 0
    const room = Math.max(0, box.clientHeight - header - hit.offsetHeight)
    // 短文档优先保留完整操作栏。长段落从首行开始阅读。
    const top = hit.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop
    box.scrollTop = top + hit.offsetHeight <= box.clientHeight ? 0 : top - header - Math.max(8, room / 2)
}

//打开资料详情或定位指定原文片段
async function openDetail(row: DocumentItem | ChunkTarget | SearchHit) {
    const box = dialog.value

    if(!box || box.open) return

    //记录本次请求序号
    const current = ++requestId

    //根据查询结果类型获取资料ID
    const id = 'chunk_id' in row
        ? row.document_id
        : row.id

    //清空上一次的详情状态
    detail.value = null
    hitId.value = null
    detailError.value = ''
    deleteError.value = ''
    notice.value = ''

    //打开弹窗
    box.showModal()
    box.scrollTop = 0

    try {
        const doc = await getDocument(id)
        if (current !== requestId || !box.open) return
        const ids = new Set(doc.chunks.map(c => c.id))
        syncDocument(doc.id, doc.title, chunkId => ids.has(chunkId))

        detail.value = doc

        //从原文检索结果进入
        if('chunk_id' in row) {
            hitId.value = doc.chunks.find(
                c => c.id === row.chunk_id && doc.id === row.document_id &&
                    (!('content' in row) || (c.content === row.content && c.position === row.position))
            )?.id ?? null
            if (hitId.value !== null && 'document_title' in row && doc.title !== row.document_title) {
                notice.value = '资料已更名，当前段落内容未变。'
            }

        //从资料列表进入
        }else if (doc.updated_at === row.updated_at) {
            hitId.value = doc.chunks.find(
                c => c.position === row.match_position
            )?.id ?? null
        }

        //检查原来的命中段落是否仍然有效
        if(
            hitId.value === null &&
            ('chunk_id' in row || row.match_position !== null)
        ) {
            notice.value = '资料已更新，原片段无法定位。'
        }

        //等待Vue完成页面更新
        await nextTick()

        //自动滚动到命中段落
        jumpToHit()
    }catch(error) {
        if(current !== requestId || !box.open) return

        detailError.value = '资料加载失败，请关闭后重试'

        if(axios.isAxiosError<{ message: string}>(error)){
            detailError.value = error.response?.data?.message || detailError.value
        }
    }

}

//向父组件公开资料详情及原文定位方法
defineExpose({openDetail, openCreate, focusKeyword})


//组件挂载时自动获取资料列表
onMounted(resetSearch)
</script>

<template>
    <section class="library">
        <header>
            <div>
                <h2>个人资料库</h2>
                <p>整理课程原文，选择片段作为任务来源。</p>
            </div>
            <button type="button" :disabled="loading || saving" @click="openCreate">
                <Glyph name="add" :size="17" />新增资料
            </button>
        </header>

        <!-- 保存成功提示-->
        <p v-if="saveMessage" role="status">{{ saveMessage }}</p>

        <!-- 已选择的原文片段 -->
        <section v-if="selectedSources.length" class="selection-tray" aria-label="已选片段">
            <h3>已选片段（{{ selectedSources.length }}）</h3>

            <ol>
                <li
                    v-for="source in selectedSources"
                    :key="source.chunk_id"
                >
                    <span>{{ source.document_title }} · 第{{ source.chunk_position }}段</span>
                    <small v-if="source.unavailable" class="source-alert">来源已更新或删除</small>

                    <button type="button" @click="removeSource(source.chunk_id)">
                        移除
                    </button>
                </li>
            </ol>

            <p v-if="hasUnavailable" role="alert" class="source-alert">请移除失效片段，或重新选择更新后的原文。</p>
            <div class="source-actions">
                <button type="button" @click="clearSources">清空选择</button>
                <button type="button" :disabled="hasUnavailable || taskSaving" @click="emit('create-task')">创建新任务</button>
                <button type="button" class="primary" :disabled="hasUnavailable || taskSaving"
                    @click="targetSources = selectedSources">添加到已有任务</button>
            </div>
        </section>

        <!-- 搜索区域 -->
        <form @submit.prevent="load('documents',keyword.trim(),1)">
            <input
                ref="keywordInput"
                v-model="keyword"
                type="search"
                aria-label="关键词"
                placeholder="输入标题或关键词"
                />

            <button type="submit" :disabled="loading">
                <Glyph name="search" :size="17" />搜索资料
            </button>

            <button type="button" :disabled="loading || !keyword.trim()" @click="load('search',keyword.trim(),1)">
                检索原文
            </button>

            <button type="button" :disabled="loading" @click="resetSearch">
                重置
            </button>

        </form>

        <!-- 加载状态 -->
        <p v-if="loading" role="status">正在加载</p>

        <!-- 错误状态-->
        <p v-else-if="errorMessage" role="alert">{{ errorMessage }}
        <button type="button" @click="goTo(active.page)">重试</button>
        </p>

        <!-- 查询结果 -->
        <template v-else>
            <p class="matches" aria-live="polite">
                {{ active.q ? '“' + active.q + '”' : '全部资料' }}
                ·共 {{ total }}
                {{ active.mode === 'documents' ? '份资料' : '个原文片段' }}
            </p>

            <!-- 空结果 -->
            <div v-if="!total" class="empty-state">
                <Glyph :name="active.q ? 'file' : 'upload'" :size="34" />
                <strong>{{ active.q ? '没有匹配结果' : '暂无资料' }}</strong>
                {{ active.q ? '换个关键词，或重置搜索条件。' : '点击「新增资料」，导入 Word、PDF、Markdown 或直接粘贴正文。' }}
            </div>

            <!-- 遍历查询结果 -->
            <article
                v-for="row in rows"
                :key="'chunk_id' in row ? 'c' + row.chunk_id : 'd' + row.id">

                <Glyph :name="'chunk_id' in row ? 'layers' : 'file'" :size="21" />
                <!-- 原文片段 -->
                <template v-if="'chunk_id' in row">
                    <strong>
                        {{ row.document_title }}· 第{{ row.position }}段
                    </strong>

                    <p class="content">{{ row.content }}</p>

                    <!-- 从检索结果直接选择任务来源 -->
                    <label>
                        <input
                            type="checkbox"
                            :aria-label="'选择《' + row.document_title + '》第' + row.position + '段作为任务来源'"
                            :checked="isSelected(row.chunk_id)"
                            @change="toggleSearchHit(row)"
                        />
                        作为任务来源
                    </label>
                </template>

                <!-- 资料列表 -->
                <template v-else>
                    <strong>{{ row.title }}</strong>

                    <span v-if="row.match_position !== null">
                        · 正文首次命中第{{ row.match_position }}段
                    </span>

                    <small>更新于 {{ new Date(row.updated_at).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) }}</small>
                </template>

                <!-- 查看详情或定位原文 -->
                <div class="row-actions">
                    <button v-if="'id' in row && !/[《》]/.test(row.title)" type="button"
                        :disabled="!canAsk" :title="canAsk ? '将资料标题插入提问框' : '请先完成正在处理的提问或记忆'"
                        @click="emit('ask', row.title)">
                        <Glyph name="qa" :size="16" />指定提问
                    </button>
                    <button type="button" @click="openDetail(row)">
                        {{ 'chunk_id' in row ? '定位原文' : '查看详情' }}<Glyph name="right" :size="14" />
                    </button>
                </div>
            </article>

            <!-- 分页区域 -->
            <nav v-if="total > pageSize || active.page > 1" aria-label="资料库分页">
                <button :disabled="active.page === 1" @click="goTo(active.page - 1)">
                    上一页
                </button>

                第{{ active.page }}页

                <button :disabled="active.page * pageSize >= total" @click="goTo(active.page + 1)">
                    下一页
                </button>
            </nav>
        </template>

        <!-- 问答与任务也能在不切换面板的情况下打开资料。 -->
        <Teleport to="body">
        <!-- 新增资料弹窗 -->
        <dialog ref="editor" class="document-editor" aria-labelledby="editor-title" @cancel.prevent="closeEditor">
            <form class="editor-form" novalidate @submit.prevent="saveDocument">
                <h3 id="editor-title">
                    {{ editingId === null ? '新增资料' : '编辑资料' }}
                </h3>

                <template v-if="editingId === null">
                    <input ref="fileInput" id="doc-file" hidden type="file" :accept="fileTypes"
                        @change="importFiles(fileInput?.files ?? null)" />
                    <button type="button" class="import-file" :class="{ dragging }"
                        :disabled="saving || importing" @click="fileInput?.click()"
                        @dragover.prevent="dragging = true" @dragleave="dragging = false"
                        @drop.prevent="importFiles($event.dataTransfer?.files ?? null)">
                        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                            stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                            <path d="M12 15V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>
                        </svg>
                        <span>
                            <strong>{{ importing ? '正在提取文字…' : imported ? '更换文件' : '选择文件或拖放到这里' }}</strong>
                            <small>Word (.docx) · Markdown · PDF · TXT　单个文件 ≤ 10 MB</small>
                        </span>
                    </button>
                    <div class="import-note" role="status">
                        <template v-if="imported">
                            已读取 {{ imported.name }}，请核对正文和分段。{{ imported.warning }}
                        </template>
                        <template v-else>也可以直接填写下方内容。仅保存标题和正文，不保存原文件。</template>
                    </div>
                </template>

                <!-- 资料标题 -->
                <label for="doc-title">资料标题（最多200个字符）</label>

                <input
                    id="doc-title"
                    v-model="draftTitle"
                    :disabled="saving || importing"
                    required
                    autofocus
                />

                <!-- 资料正文-->
                <label for="doc-body">资料正文
                    <span v-if="imported" class="import-note">· 预计 {{ estimateChunks(draftBody) }} 段，可用空行调整</span>
                </label>

                <textarea
                    id="doc-body"
                    v-model="draftBody"
                    rows="8"
                    :disabled="saving || importing"
                    required
                ></textarea>

                <!-- 保存失败提示 -->
                <p v-if="saveError" role="alert">{{ saveError }}</p>

                <!-- 操作按钮 -->
                <div class="editor-actions">
                    <button type="button" :disabled="saving" @click="closeEditor">
                        取消
                    </button>

                    <button type="submit" :disabled="saving || importing">
                        {{ saving ? '保存中...' : (editingId === null ? '保存资料' : '保存修改') }}
                    </button>
                </div>
            </form>
        </dialog>

        <!-- 资料详情弹窗 -->
        <dialog class="reader" ref="dialog" aria-labelledby="detail-title" @cancel="deleting && $event.preventDefault()">

            <!-- 弹窗标题 -->
            <header>
                <h3 id="detail-title"> {{ detail?.title ?? '资料详情' }} </h3>

                <button v-if="hitId" type="button" class="jump" @click="jumpToHit">回到命中段</button>
                <button type="button" :disabled="deleting" @click="dialog?.close()">
                    关闭
                </button>
            </header>

            <!-- 请求失败-->
            <p v-if="detailError" role="alert"> {{ detailError }} </p>

            <!-- 正在加载 -->
            <p v-else-if="!detail" role="status">正在加载资料...</p>

            <!-- 资料内容 -->
            <template v-else>
                <div class="detail-actions">
                    <p role="status">共{{ detail.chunk_count }}段 · 跨资料已选{{ selectedSources.length }}段</p>
                    <button type="button" :disabled="deleting" @click="openEdit">编辑资料</button>
                    <button type="button" :disabled="deleting" @click="deleteDocument">
                        {{ deleting ? '删除中...' : '删除资料' }}
                    </button>
                </div>

                <!-- 删除失败提示 -->
                <p v-if="deleteError" role="alert">{{ deleteError }}</p>

                <p v-if="notice" role="status">{{ notice }}</p>

                <!-- 遍历全部段落-->
                <article
                    v-for="chunk in detail.chunks"
                    :key="chunk.id"
                    :class="{hit : chunk.id === hitId}">

                    <strong>
                        第{{ chunk.position }}段
                    </strong>

                    <span v-if="chunk.id === hitId">
                        · 当前命中
                    </span>

                    <!-- 选择当前片段作为任务来源 -->
                    <label>
                        <input
                            type="checkbox"
                            :aria-label="'选择第' + chunk.position + '段作为任务来源'"
                            :checked="isSelected(chunk.id)"
                            :disabled="deleting"
                            @change="toggleDetailChunk(chunk)"
                        />
                        作为任务来源
                    </label>

                    <!-- 原文内容 -->
                    <p class="content">{{ chunk.content }}</p>
                </article>
            </template>
        </dialog>
        </Teleport>
        <TaskPickerDialog v-if="targetSources" :sources="targetSources" :token="token"
            @cancel="targetSources = null" @added="addedToTask" />
    </section>
</template>

<style scoped>
.selection-tray {
    margin-block: 16px;
    padding: 16px;
    background: var(--accent-bg);
    border: 1px solid var(--line);
    border-radius: 12px;
}
.selection-tray h3 { margin: 0; font-size: 1rem; }
.selection-tray ol { margin: 8px 0; padding: 0; max-height: 13rem; overflow-y: auto; }
.selection-tray li { display: flex; align-items: center; gap: 8px; padding: 4px 0; }
.selection-tray li small { width: auto; }
.selection-tray li button {
    margin-left: auto; border: none; background: transparent; color: var(--text);
    flex-shrink: 0; cursor: pointer; font-size: .88rem;
}
.library {
    margin: 24px auto;
    padding: 16px;
    max-width: 760px;
    text-align: left;
    overflow-wrap: anywhere;
}

form,
nav {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin: 12px 0;
}

input {
    flex: 1 1 220px;
    min-width: 0;
}

input,
button {
    font: inherit;
    padding: 6px 10px;
}

article {
    border-top: 1px solid var(--border);
    padding: 12px 0;
}

strong {
    color: var(--text-h);
}

small {
    display: block;
}

.content {
    white-space: pre-wrap;
}

/* 资料详情弹窗 */
dialog:not(.source-picker) {
    width: min(680px, 88vw);
    max-height: 75vh;
    box-sizing: border-box;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--bg);
    color: var(--text-h);
    text-align: left;
    overflow-wrap: anywhere;
    padding: 0 18px 18px;
}

/* 弹窗背景遮罩 */
dialog::backdrop {
    background: rgb(0 0 0 / 40%);
}

/* 固定弹窗标题 */
dialog header {
    position: sticky;
    top: 0;
    background: var(--bg);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding-block: 14px;
}

dialog header h3 { font-size: 19px; margin: 0; max-height: 4.5em; overflow-y: auto; }
dialog article { font-size: 16px; padding-inline: 10px; }
dialog article label { display: inline-flex; gap: 4px; align-items: center; margin-left: 12px; font-size: 14px; color: var(--text); }
dialog article input { flex: none; width: 16px; height: 16px; margin: 0; accent-color: var(--action); }
dialog article p { margin-top: 5px; }
.detail-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; font-size: 14px; color: var(--text); }
.detail-actions p { margin-right: auto; }
dialog button {
    flex-shrink: 0;
    cursor: pointer;
    background: var(--bg);
    color: var(--text-h);
    font-size: 14px;
    border: 1px solid var(--border);
    border-radius: 7px;
}
dialog button:hover { border-color: var(--accent); }

/* 命中段落高亮 */
.hit {
    background: var(--highlight);
    border-left: 4px solid var(--gold);
    padding-left: 12px;
    scroll-margin-top: 80px;
}

/* 新增资料表单 */
dialog.document-editor { max-height: 92dvh; }
.editor-form {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
    font-size: 16px;
}
.editor-form h3 { margin: 6px 0; }
.editor-form .import-file {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 14px;
    background: var(--accent-bg);
    border: 1px dashed var(--line);
    color: var(--accent);
    text-align: left;
    padding: 14px;
    border-radius: 10px;
}
.import-file > * { pointer-events: none; }
.import-file svg { flex: none; }
.import-file small, .import-note { font-size: 13px; color: var(--text); }
.import-file small { margin-top: 4px; }
.import-file.dragging, .import-file:hover { border-color: var(--accent); background: var(--social-bg); }
.editor-form [role=alert] { color: light-dark(#b42318, #fda29b); margin: 0; font-size: 14px; }
.editor-actions button[type=submit] { background: var(--action); color: white; }
.editor-form :disabled { opacity: .65; cursor: wait; }

/* 标题和正文输入区域 */
.editor-form input,
.editor-form textarea {
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    font: inherit;
    padding: 8px;
}

/* 正文允许纵向调整大小 */
.editor-form textarea {
    resize: vertical;
    height: clamp(115px, 23dvh, 250px);
    line-height: 1.55;
}
.editor-form input, .editor-form textarea {
    border: 1px solid var(--border);
    border-radius: 7px;
    color: var(--text-h);
    background: var(--social-bg);
}

/* 弹窗操作按钮 */
.editor-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
}

.reader header { z-index: 1; border-bottom: 1px solid var(--border); }
.reader h3 { margin-right: auto; }
.reader .jump { color: var(--accent); border: 0; background: var(--accent-bg); }
.reader .detail-actions { padding-top: 12px; }
.reader .detail-actions button:last-child { color: var(--danger); }
.reader article { padding: 17px 14px; font-size: 14px; }
.reader article .content { font-size: 16px; line-height: 1.85; margin-top: 8px; }
.reader article label { float: right; margin: 0; cursor: pointer; }
.reader .hit span { color: var(--gold); font-weight: 600; }
.reader article:has(:checked) { box-shadow: inset 0 0 0 2px var(--accent); }
.reader article:has(:checked), .reader .hit { border-radius: 8px; }
.reader article .content { clear: both; }
.matches { margin-bottom: 12px; color: var(--muted); }
.row-actions { display: flex; gap: 8px; grid-column: 3; grid-row: 1 / 4; }
@media(max-width:760px) {
    .row-actions { grid-column: 1 / -1; grid-row: auto; margin-top: 6px; }
    .reader header { flex-wrap: wrap; gap: 8px; }
    .reader h3 { font-size: 17px; }
    .reader .detail-actions p { flex-basis: 100%; }
    .reader header { padding-block: 10px; }
    .reader header button { font-size: 13px; padding: 7px; }
    dialog.reader { width: 94vw; max-height: 86dvh; padding-inline: 14px; }
    .reader article { padding: 12px 8px; }
    .reader article label { min-height: 24px; }
    .reader article .content { padding-top: 4px; }
}
@media(max-width:350px) {
    .reader article label { display: flex; float: none; }
}
</style>
