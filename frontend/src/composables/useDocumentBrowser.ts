import axios from 'axios'
import { useWorkspaceApi } from './useWorkspaceApi'
import { ref } from 'vue'
import type { SelectedSource } from '../sourceSelection'

export type DocumentItem = {
    id: number
    title: string
    updated_at: string
    match_position: number | null
}
export type SearchHit = {
    document_id: number
    document_title: string
    chunk_id: number
    position: number
    content: string
}
export type DocumentDetail = Omit<DocumentItem, 'match_position'> & {
    body: string
    chunk_count: number
    chunks: { id: number; position: number; content: string }[]
}

type Mode = 'documents' | 'search'
type Row = DocumentItem | SearchHit

export function sourceFromHit(hit: SearchHit): SelectedSource {
    return {
        chunk_id: hit.chunk_id,
        document_id: hit.document_id,
        document_title: hit.document_title,
        chunk_position: hit.position,
    }
}

export function documentHits(doc: DocumentDetail): SearchHit[] {
    return doc.chunks.map(chunk => ({
        document_id: doc.id,
        document_title: doc.title,
        chunk_id: chunk.id,
        position: chunk.position,
        content: chunk.content,
    }))
}

// 每个调用方拥有独立查询条件，翻页只使用已提交的关键词。
export function useDocumentBrowser(token: string, pageSize = 2) {
    const api = useWorkspaceApi(token)
    const keyword = ref('')
    const active = ref<{ mode: Mode; q: string; page: number }>({ mode: 'documents', q: '', page: 1 })
    const rows = ref<Row[]>([])
    const total = ref(0)
    const loading = ref(false)
    const errorMessage = ref('')
    let request = 0

    async function load(mode: Mode, q: string, page: number) {
        const current = ++request
        loading.value = true
        errorMessage.value = ''
        active.value = { mode, q, page }
        rows.value = []
        total.value = 0
        try {
            const response = await api.get<{ data: { items: Row[]; total: number } }>('/api/' + mode, {
                params: { q: q || undefined, page, page_size: pageSize },
            })
            if (current !== request) return
            rows.value = response.data.data.items
            total.value = response.data.data.total
        } catch (error) {
            if (current !== request) return
            errorMessage.value = (axios.isAxiosError(error) && error.response?.data?.message) || '加载失败，请重试'
        } finally {
            if (current === request) loading.value = false
        }
    }

    function goTo(page: number) {
        return load(active.value.mode, active.value.q, page)
    }

    function resetSearch() {
        keyword.value = ''
        return load('documents', '', 1)
    }

    async function getDocument(id: number) {
        const response = await api.get<{ data: DocumentDetail }>('/api/documents/' + id)
        return response.data.data
    }

    return { api, keyword, active, rows, total, pageSize, loading, errorMessage, load, goTo, resetSearch, getDocument }
}
