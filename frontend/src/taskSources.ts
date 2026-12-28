import axios, { type AxiosInstance } from 'axios'

export type Task = {
    id: number
    title: string
    completed: boolean
    due_date: string | null
}

export type TaskSource = {
    id: number
    document_title: string
    chunk_position: number
} & (
    | { available: true; document_id: number; chunk_id: number; content_preview: string }
    | { available: false; document_id: null; chunk_id: null; content_preview: null }
)

export type TaskDetail = Task & { sources: TaskSource[] }

export function apiMessage(error: unknown, fallback: string) {
    return (axios.isAxiosError<{ message: string }>(error) && error.response?.data?.message) || fallback
}

export async function listTasks(api: AxiosInstance, page: number, size: number, q: string, completed = '') {
    const response = await api.get<{ data: { items: Task[]; total: number } }>('/api/tasks', {
        params: { page, page_size: size, q: q || undefined, completed: completed || undefined },
    })
    return response.data.data
}

export async function getTaskDetail(api: AxiosInstance, taskId: number) {
    const response = await api.get<{ data: TaskDetail }>(`/api/tasks/${taskId}`)
    return response.data.data
}

// 普通任务和问答任务共用同一事务接口。来源快照由服务器从原文读取。
export async function createTaskWithSources(
    api: AxiosInstance, title: string, dueDate: string, ids: readonly number[],
) {
    const response = await api.post<{ data: Task }>('/api/tasks', {
        title: title.trim(),
        due_date: dueDate || null,
        source_chunk_ids: ids,
    })
    return response.data.data
}

export function linkedIds(task: TaskDetail) {
    return new Set(task.sources.flatMap(s => s.available ? [s.chunk_id] : []))
}

// 只提交片段 ID。服务端再次验证用户归属与重复项，并生成快照。
export async function addTaskSources(api: AxiosInstance, task: TaskDetail, ids: readonly number[]) {
    const existing = linkedIds(task)
    if (!ids.length || new Set(ids).size !== ids.length || ids.some(id => existing.has(id))) {
        throw new Error('请选择尚未关联的片段')
    }
    await api.post(`/api/tasks/${task.id}/sources`, { source_chunk_ids: ids })
}

export async function removeTaskSource(api: AxiosInstance, taskId: number, sourceId: number) {
    await api.delete(`/api/tasks/${taskId}/sources/${sourceId}`)
}
