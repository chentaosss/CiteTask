import { createApp } from 'vue'
import axios from 'axios'
import './style.css'
import './workspace.css'
import App from './App.vue'

// 开发时可直连本机独立的 Flask 服务。生产构建始终使用同源 /api。
if (import.meta.env.DEV && import.meta.env.VITE_API_ORIGIN) {
  const origin = import.meta.env.VITE_API_ORIGIN
  const url = new URL(origin)
  if (url.origin !== origin || url.protocol !== 'http:' ||
      !['127.0.0.1', 'localhost'].includes(url.hostname)) {
    throw new Error('VITE_API_ORIGIN 应为本机 Flask 地址，例如 http://127.0.0.1:5000')
  }
  axios.defaults.baseURL = url.origin
}

createApp(App).mount('#app')
