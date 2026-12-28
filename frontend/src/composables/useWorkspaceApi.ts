import axios from 'axios'
import { inject, onScopeDispose, type InjectionKey } from 'vue'

export const expiredKey: InjectionKey<() => void> = Symbol('expired')

// 每个组件在 setup 时绑定自己的登录会话。卸载后到达的 401 不能影响新账号。
export function useWorkspaceApi(token: string, signal?: AbortSignal) {
  const expire = inject(expiredKey)
  if (!expire) throw new Error('工作区未提供会话处理器')
  let active = true
  onScopeDispose(() => { active = false })
  const api = axios.create({
    headers: { Authorization: 'Bearer ' + token },
    timeout: 15000, signal,
  })
  api.interceptors.response.use(undefined, error => {
    if (active && axios.isAxiosError(error) && error.response?.status === 401) expire()
    return Promise.reject(error)
  })
  return api
}
