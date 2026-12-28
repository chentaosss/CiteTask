<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { useDocumentBrowser } from '../composables/useDocumentBrowser'
import Glyph from './Glyph.vue'

const props = defineProps<{ token: string }>()
const emit = defineEmits<{ insert: [title: string]; add: [] }>()
const { rows, keyword, total, loading, active, errorMessage, pageSize, load, goTo, resetSearch } = useDocumentBrowser(props.token, 6)
const dialog = ref<HTMLDialogElement>()
const search = ref<HTMLInputElement>()
async function open() {
  dialog.value?.showModal()
  await nextTick()
  search.value?.focus()
  await resetSearch()
}
function insert(title: string) {
  dialog.value?.close()
  emit('insert', title)
}
</script>

<template>
  <button type="button" class="scope" @click="open" aria-haspopup="dialog">
    <Glyph name="book" :size="17" />指定资料<Glyph name="down" :size="14" />
  </button>
  <Teleport to="body">
    <dialog ref="dialog" aria-labelledby="choose-title">
      <header><h3 id="choose-title">指定资料</h3><button type="button" @click="dialog?.close()">关闭</button></header>
      <p>点击标题插入问题。再次选择可对比多份资料。</p>
      <form @submit.prevent="load('documents', keyword.trim(), 1)">
        <input ref="search" type="search" placeholder="输入标题或关键词" aria-label="查找资料" v-model="keyword" />
        <button :disabled="loading">搜索</button>
      </form>
      <p v-if="loading" role="status">正在查找资料…</p>
      <p v-else-if="errorMessage" role="alert">{{ errorMessage }}</p>
      <template v-else>
        <template v-for="row in rows">
          <button v-if="'id' in row" :key="row.id" type="button" class="choice" :disabled="/[《》]/.test(row.title)"
            @click="insert(row.title)">
            <Glyph name="file" :size="17" />{{ row.title }}
            <small v-if="/[《》]/.test(row.title)">请先移除标题中的书名号</small><Glyph v-else name="add" :size="17" />
          </button>
        </template>
        <p v-if="!total && active.q">没有匹配的资料，请换个关键词。</p>
        <button v-else-if="!total" type="button" @click="dialog?.close(); emit('add')">添加第一份资料</button>
      </template>
      <footer v-if="total > pageSize">
        <button type="button" :disabled="active.page === 1" @click="goTo(active.page-1)">上一页</button>
        {{ active.page }} / {{ Math.ceil(total / pageSize) }}
        <button type="button" :disabled="active.page * pageSize >= total" @click="goTo(active.page+1)">下一页</button>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
dialog { width: min(450px,90vw); box-sizing: border-box; padding: 22px; font-size: 14px; max-height: 80dvh; }
h3 { margin: 0; font-size: 19px; }
p,footer { color: var(--text); }
header,form,footer,button { display: flex; align-items: center; gap: 8px; }
header,footer { justify-content: space-between; }
button { font: inherit; background: none; color: var(--accent); border: none; padding: 9px; }
.scope { font-size: 13px; background: var(--hover); color: var(--label); border-radius: 10px; padding: 7px 11px; gap: 7px; }
button:enabled:hover { background: var(--accent-bg); color: var(--accent); }
form,footer { margin-top: 14px; }
form { margin-bottom: 12px; }
input { min-width: 0; flex: 1; padding: 10px; font: inherit; border: 1px solid var(--line); }
.choice { width: 100%; text-align: left; padding: 13px 9px; color: var(--label); overflow-wrap: anywhere; }
.choice svg:last-child { margin-left: auto; }
</style>
