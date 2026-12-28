import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// 临时 SQL 预览可以与本机工作区并行，依赖缓存和开发进程锁按端口隔离。
const previewPort = process.env.COURSE_PREVIEW_PORT
export default defineConfig({
  cacheDir: previewPort && /^\d{4,5}$/.test(previewPort)
    ? `node_modules/.vite-preview-${previewPort}`
    : undefined,
  plugins: [vue(), {
    // 中文 PDF 可能依赖内置字符映射，构建时保留 PDF.js 按名称读取的本地资源。
    name: 'pdf-text-assets',
    apply: 'build',
    generateBundle() {
      const root = join(import.meta.dirname, 'node_modules/pdfjs-dist')
      const files = ['cmaps', 'standard_fonts'].flatMap(dir =>
        readdirSync(join(root, dir)).map(name => dir + '/' + name))
      for (const file of ['LICENSE', ...files]) {
        this.emitFile({ type: 'asset', fileName: 'assets/pdfjs/' + file, source: readFileSync(join(root, file)) })
      }
    },
  }],
  server: {
    proxy: process.env.VITE_API_ORIGIN ? undefined : {
      '/api': 'http://127.0.0.1:5000',
    },
  },
})
