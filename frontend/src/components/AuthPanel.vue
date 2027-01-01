<script setup lang="ts">
import Glyph from './Glyph.vue'
import axios from 'axios'
import { nextTick, ref } from 'vue'

type User = { id: number; username: string }
type Session = { access_token: string; user: User }
const props = defineProps<{ previousUsername: string; expired: boolean }>()
const emit = defineEmits<{ authenticated: [token: string, user: User] }>()

const registering = ref(false)
const username = ref(props.previousUsername)
const password = ref('')
const confirmation = ref('')
const visible = ref(false)
const busy = ref(false)
const message = ref(props.expired ? '登录已过期，请重新登录' : '')
const nameInput = ref<HTMLInputElement>()
const passwordInput = ref<HTMLInputElement>()
const confirmationInput = ref<HTMLInputElement>()

async function switchMode() {
  if (busy.value) return
  visible.value = false
  registering.value = !registering.value
  message.value = password.value = confirmation.value = ''
  if (registering.value && username.value === props.previousUsername) username.value = ''
  await nextTick()
  nameInput.value?.focus()
}

function invalid(text: string, input?: HTMLInputElement) {
  message.value = text
  input?.focus()
}

async function submit() {
  if (busy.value) return
  const name = username.value.trim()
  if (!name) return invalid('请输入用户名', nameInput.value)
  if (!password.value) return invalid('请输入密码', passwordInput.value)
  if (registering.value) {
    if ([...name].length > 64) return invalid('用户名最多 64 个字符', nameInput.value)
    const length = [...password.value].length
    if (length < 8 || length > 128) return invalid('密码长度应为 8 到 128 个字符', passwordInput.value)
    if (!password.value.trim()) return invalid('密码不能全为空白字符', passwordInput.value)
    if (!confirmation.value) return invalid('请再次输入密码', confirmationInput.value)
    if (password.value !== confirmation.value) return invalid('两次输入的密码不一致', confirmationInput.value)
  }
  message.value = ''
  busy.value = true
  try {
    const path = registering.value ? '/api/auth/register' : '/api/auth/login'
    const { data } = await axios.post<{ data: Session }>(path, {
      username: name, password: password.value,
    }, { timeout: 15000 })
    emit('authenticated', data.data.access_token, data.data.user)
  } catch (error) {
    const response = axios.isAxiosError<{ message: string }>(error) ? error.response : undefined
    message.value = response?.data?.message || (registering.value
      ? '暂时无法确认注册结果，请先尝试登录。'
      : '登录请求失败，请重试')
    if (!registering.value) password.value = ''
    await nextTick()
    if (response?.status === 409) nameInput.value?.select()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form :key="registering ? 'register' : 'login'" class="login" aria-labelledby="auth-heading"
    novalidate @submit.prevent="submit" @input="message = ''">
    <header>
      <h2 id="auth-heading">{{ registering ? '注册账号' : '登录工作区' }}</h2>
      <p>{{ registering ? '注册后即可进入你的个人工作区。' : '欢迎回来，继续上次的学习。' }}</p>
    </header>
    <div>
      <label for="username">用户名</label>
      <input id="username" name="username" type="text" ref="nameInput" v-model="username" autocomplete="username"
        placeholder="请输入用户名" :readonly="busy" required />
    </div>
    <div>
      <label for="password">密码</label>
      <div class="credential">
        <input id="password" name="password" ref="passwordInput" v-model="password" :type="visible ? 'text' : 'password'"
          :autocomplete="registering ? 'new-password' : 'current-password'"
          :placeholder="registering ? '请设置密码' : '请输入密码'"
          :aria-describedby="registering ? 'password-hint' : undefined" :readonly="busy" required />
        <button type="button" :aria-label="visible ? '隐藏密码' : '显示密码'" :disabled="busy" @click="visible = !visible">
          <Glyph :name="visible ? 'hide' : 'eye'" :size="18" />
        </button>
      </div>
      <p v-if="registering" id="password-hint">8～128 个字符，不能全为空格</p>
    </div>
    <div v-if="registering">
      <label for="confirmation">确认密码</label>
      <input id="confirmation" name="confirmation" ref="confirmationInput" v-model="confirmation" type="password"
        autocomplete="new-password" placeholder="请再次输入密码" :readonly="busy" required />
    </div>
    <p v-if="message" role="alert">{{ message }}</p>
    <button type="submit" :disabled="busy">
      {{ registering ? (busy ? '正在注册…' : '注册并进入工作区') : (busy ? '正在登录…' : '登录') }}
      <Glyph v-if="!busy" name="forward" :size="18" />
    </button>
    <p class="switch">
      {{ registering ? '已有账号？' : '还没有账号？' }}
      <button type="button" :disabled="busy" @click="switchMode">{{ registering ? '返回登录' : '立即注册' }}</button>
    </p>
  </form>
</template>

<style scoped>
.login {
  box-sizing: border-box;
  width: 100%;
  padding: clamp(24px, 3.2vw, 38px);
  background: var(--bg);
  display: grid; gap: 20px; border: 1px solid var(--border); border-radius: 22px;
  box-shadow: var(--shadow), 0 26px 80px #2c442a0d;
}
h2 { font-size: 28px; margin-bottom: 6px; }
label { color: var(--text-h); font-size: 14px; font-weight: 600; }
p { font-size: 14px; }
input, button { font: inherit; border-radius: 10px; }
input {
  box-sizing: border-box; width: 100%; margin-top: 6px; padding: 10px 14px;
  border: 1px solid var(--line); background: var(--social-bg); color: var(--text-h);
}
input::placeholder { color: var(--muted); font-size: 14px; }
input:focus { outline: 3px solid var(--active); border-color: var(--accent); }
.credential { position: relative; }
.credential input { padding-right: 46px; }
.credential button { position: absolute; right: 2px; inset-block: 8px 2px; width: 42px; display: grid; place-items: center; color: var(--text); }
#password-hint { margin-top: 5px; font-size: 13px; }
button { border: 0; font-weight: 600; background: none; color: var(--accent); }
button[type=submit] {
  color: white; background: var(--action); padding: 12px;
  display: flex; align-items: center; gap: 10px; justify-content: center;
}
button[type=submit]:enabled:hover { filter: brightness(.93); }
.switch { text-align: center; }
.switch button { padding: 3px; }
.switch button:hover { text-decoration: underline; }
[role=alert] { color: var(--danger); }
@media (max-width: 760px) {
  .login { gap: 13px; padding: 22px; border-radius: 18px; }
  h2 { font-size: 23px; }
  input { padding-block: 8px; }
}
@media (max-width: 760px) and (max-height: 740px) {
  .login { gap: 10px; padding-block: 17px; }
}
</style>
