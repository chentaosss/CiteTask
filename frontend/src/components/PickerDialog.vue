<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{
    title: string
    busy: boolean
    error: string
    count: number
    disabled?: boolean
}>()
const emit = defineEmits<{ cancel: []; confirm: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())

function cancel() {
    if (!props.busy) emit('cancel')
}
</script>

<template>
    <dialog class="source-picker" ref="dialog" :aria-label="title" @cancel.prevent="cancel">
        <header>
            <h3>{{ title }}</h3>
            <button type="button" :disabled="busy" @click="cancel">关闭</button>
        </header>
        <div class="picker-controls">
            <slot name="controls" />
        </div>
        <div class="picker-scroll">
            <slot />
        </div>
        <footer>
            <p v-if="error" role="alert">{{ error }}</p>
            <slot name="summary" />
            <button type="button" :disabled="busy" @click="cancel">取消</button>
            <button class="primary" type="button" :disabled="busy || disabled || !count"
                @click="emit('confirm')">
                {{ busy ? '正在添加…' : '确认添加（' + count + '）' }}
            </button>
        </footer>
    </dialog>
</template>

<style>
.source-picker {
    width: min(42rem, 94vw);
    max-width: 94vw;
    max-height: 90dvh;
    box-sizing: border-box;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: 16px;
    text-align: left;
    color: var(--text-h);
    background: var(--bg);
    box-shadow: var(--shadow);
    overflow-wrap: anywhere;
}
.source-picker[open] { display: flex; flex-direction: column; }
.source-picker::backdrop { background: rgb(20 13 33 / 48%); }
.source-picker :is(header, footer, form, nav, .line) {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
}
.source-picker :is(header, footer, .picker-controls, .picker-scroll) {
    padding: 12px 18px;
    flex-shrink: 0;
}
.source-picker .picker-controls { padding-top: 0; border-bottom: 1px solid var(--border); }
.source-picker .picker-scroll { flex: 1 1 auto; min-height: 6rem; overflow-y: auto; overscroll-behavior: contain; }
.source-picker footer { justify-content: flex-end; border-top: 1px solid var(--border); }
.source-picker header { justify-content: space-between; }
.source-picker h3 { margin: 0; font-size: 1.18rem; }
.source-picker form { margin-top: 10px; }
.source-picker :is(button, input[type=search]), .source-actions button, .task-detail button {
    border: 1px solid var(--border);
    background: var(--bg);
    border-radius: 7px;
    font: inherit;
    font-size: .88rem;
    padding: 7px 11px;
    color: var(--text-h);
}
.source-picker input[type=search] { min-width: 7rem; flex: 1; }
.source-picker button:disabled, .source-actions button:disabled, .task-detail button:disabled { opacity: .5; }
:is(.source-picker,.source-actions,.task-detail) button:enabled { cursor: pointer; }
:is(.source-picker,.source-actions,.task-detail) button:enabled:hover { border-color: var(--accent); }
:is(.source-picker,.source-actions,.task-detail) button.primary { background: #6c36b8; color: white; border-color: transparent; }
.source-picker :is(input[type=radio],input[type=checkbox]) { accent-color: #733cc1; width: 1rem; height: 1rem; margin: 4px 0; }
.source-picker .choice {
    display: grid;
    grid-template-columns: auto minmax(0,1fr);
    gap: 10px;
    border-radius: 8px;
    padding: 10px;
    cursor: pointer;
    white-space: pre-wrap;
}
.source-picker .choice:has(input:checked) { background: var(--accent-bg); }
.source-picker .choice:has(input:disabled) { color: var(--text); cursor: default; }
.source-picker .choice:has(input:disabled:checked) { background: var(--code-bg); }
.source-picker .choice small { display: block; color: var(--text); }
.source-picker nav { justify-content: center; margin-top: 12px; }
.source-picker .summary { margin-right: auto; font-size: .88rem; }
.source-picker .muted { font-size: .87rem; color: var(--text); }
.source-picker [role=alert], .task-detail [role=alert], .source-alert {
    width: 100%; color: #a13032;
}
@media (prefers-color-scheme: dark) {
    .source-picker [role=alert], .task-detail [role=alert], .source-alert { color: #ffaaaa; }
}
@media (max-width: 540px) {
    .source-picker :is(header, footer, .picker-controls, .picker-scroll) { padding: 8px 12px; }
    .source-picker input[type=search] { flex-basis: 100%; }
    .source-picker .summary { width: 100%; }
}
</style>
