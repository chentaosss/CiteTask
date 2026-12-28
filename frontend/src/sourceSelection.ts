import { computed, inject, reactive, type InjectionKey } from 'vue'

//已选择的原文片段类型
export type SelectedSource = {
    chunk_id: number
    document_id: number
    document_title: string
    chunk_position: number
    unavailable?: boolean
}

//创建来源选择状态
export function createSourceSelection() {
    //使用片段ID作为唯一键
    const byId = reactive(new Map<number, SelectedSource>())

    //全部已选择的来源信息
    const selectedSources = computed(() => Array.from(byId.values()))

    //全部已选择的片段ID
    const selectedChunkIds = computed(() => Array.from(byId.keys()))

    //判断指定片段是否已被选择
    function isSelected(chunkId: number) {
        return byId.has(chunkId)
    }

    //选择原文片段
    function selectSource(source: SelectedSource) {
        byId.set(source.chunk_id, { ...source })
    }

    //取消选择指定片段
    function removeSource(chunkId: number) {
        byId.delete(chunkId)
    }

    // 只清理请求发出时选中的对象。取消后重新勾选会生成新对象。
    function consumeSources(submitted: readonly SelectedSource[]) {
        for (const source of submitted) {
            if (byId.get(source.chunk_id) === source) removeSource(source.chunk_id)
        }
    }

    // 失效的选择保留到用户明确移除，避免意外提交不完整的任务。
    function syncDocument(id: number, title: string, valid: (chunkId: number) => boolean) {
        for (const source of byId.values()) {
            if (source.document_id !== id || source.unavailable) continue
            if (valid(source.chunk_id)) source.document_title = title
            else source.unavailable = true
        }
    }

    const hasUnavailable = computed(() => selectedSources.value.some(s => s.unavailable))

    //清空全部选择
    function clearSources() {
        byId.clear()
    }

    //向外部提供选择状态及操作方法
    return {
        selectedSources,
        selectedChunkIds,
        consumeSources,
        syncDocument,
        hasUnavailable,
        isSelected,
        selectSource,
        removeSource,
        clearSources,
    }
}

//定义带有类型信息的依赖注入键
export const sourceSelectionKey: InjectionKey<
    ReturnType<typeof createSourceSelection>
> = Symbol('sourceSelection')

//获取共享的来源选择状态
export function useSourceSelection() {
    const selection = inject(sourceSelectionKey)

    //检查父组件是否已经提供选择状态
    if (!selection) {
        throw new Error('未提供来源选择状态')
    }

    return selection
}
