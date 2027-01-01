<script setup lang="ts">
const paths = {
  eye: 'M2 12Q12 -4 22 12Q12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  hide: 'M3 3l18 18M9 5.1Q16 3 22 12l-3 3.5M5 8l-3 4q6 9 13 7',
  forward: 'M3 12h17m-7-7 7 7-7 7',
  check: 'M4 12l5 5L20 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  reply: 'M9 4 3 10l6 6M4 10h10q7 0 7 10',
  edit: 'M4 16 16 4q2-2 4 0t0 4L8 20l-5 1ZM14 6l4 4',
  trash: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  calendar: 'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18',

  qa: 'M20.8 12.4a9 9 0 0 1-13.4 7.3L3 21l1.3-4.4A9 9 0 0 1 12 3m-.5 6.2c.6 2.9 1.2 3.5 4 4-2.8.6-3.4 1.2-4 4-.5-2.8-1.2-3.4-4-4 2.8-.5 3.5-1.1 4-4ZM18 2c.5 2.5 1.2 3.2 3.7 3.7-2.5.5-3.2 1.2-3.7 3.7-.5-2.5-1.2-3.2-3.7-3.7C16.8 5.2 17.5 4.5 18 2Z',
  documents: 'M3 4h4v16H3zM7 4h5v16H7zM13 5l4-1 4 15-4 1zM3 15h9',
  tasks: 'M21 11v7a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3h10M8 11.5l4 4L21 5',
  memories: 'M3 7h4m5 0h9M3 17h10m5 0h3M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm6 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z',
  file: 'M6 2.5h8l5 5V20a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 20V4A1.5 1.5 0 0 1 6 2.5ZM14 3v5h5M8 12h7m-7 4h5',
  sidebar: 'M5 3.5h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2ZM9 4v16',
  logout: 'M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m6-13 5 5-5 5M8 12h13',
  add: 'M4 12h16M12 4v16',
  right: 'M9 5l7 7-7 7',
  enter: 'M6 18 18 6M7 6h11v11',
  send: 'M12 20V4m-7 7 7-7 7 7',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 1.5V4m0 16v2.5M1.5 12H4m16 0h2.5M4.5 4.5 6.3 6.3m11.4 11.4 1.8 1.8M4.5 19.5l1.8-1.8M17.7 6.3l1.8-1.8',
  moon: 'M20.8 14A9.1 9.1 0 0 1 10 3.2a9 9 0 1 0 10.8 10.8Z',
  shield: 'm12 2 8 3v6c0 5-4 8.5-8 11-4-2.5-8-6-8-11V5l8-3ZM8.8 11.6l2.2 2.2 4.5-4.6',
  refresh: 'M3 4v6h6m12 10v-6h-6M3.5 10a9 9 0 0 1 16.6-2M4 16a9 9 0 0 0 16.5-2',
  light: 'M9 17c0-4-4-4-4-9a7 7 0 0 1 14 0c0 5-4 5-4 9H9Zm1 4h4',
  book: 'M2 5q5-2 10 1 5-3 10-1v14q-5-2-10 1-5-3-10-1ZM12 6v14',
  copy: 'M9 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V10a2 2 0 0 1 2-2ZM4 16H3V4a2 2 0 0 1 2-2h10v2',
  upload: 'M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4M12 16V3m-5 5 5-5 5 5',
  layers: 'm2 8 10-5 10 5-10 5-10-5Zm0 4 10 5 10-5M2 16l10 5 10-5',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-5v5l3 2',
  down: 'm6 9 6 6 6-6',
}
defineProps<{ name: keyof typeof paths; size?: number }>()
</script>

<template>
  <svg :width="size ?? 20" :height="size ?? 20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
