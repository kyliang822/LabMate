<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { ref, onMounted, onUnmounted, watch as watchValue } from 'vue'
import Devices from './Devices.vue'
import Engineering from './Engineering.vue'
import Materials from './Materials.vue'
import { invalidatesSession, SESSION_EXPIRED } from './apiSession'
import Reservations from './Reservations.vue'
import WorkOrders from './WorkOrders.vue'
import QuestionAnswer from './QuestionAnswer.vue'
import AssistantDraft from './AssistantDraft.vue'
type Task = { task_id: string; status: string; stage: string; attempts: number; retries: number; error_code: string | null }
const token = ref(''), file = ref<File | null>(null), taskId = ref(''), task = ref<Task | null>(null)
const repairSeed = ref<{device_id: string; text: string}>()
const actor = ref<{role: string}>(), catalogVersion = ref(0)
const uploading=ref(false), restoring=ref(true)
const materialsVersion = ref(0)
const uploadDevice = ref(''), uploadDevices = ref<{device_id: string; name: string}[]>([])
const username = ref(''), password = ref('')
const busy = ref(false), error = ref(''), watching = ref(false)
const labels: Record<string, string> = { queued: '排队中', processing: '处理中', ready: '已就绪', failed: '失败' }
let timer: ReturnType<typeof setTimeout> | undefined
let uploadKey = crypto.randomUUID(), retryKey = crypto.randomUUID()
function stop() { watching.value = false; clearTimeout(timer) }
function uploadScopeChanged() { uploadKey = crypto.randomUUID() }
function changed(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  uploadKey = crypto.randomUUID()
}
async function api(path: string, options: RequestInit = {}) {
  const sentToken = token.value
  const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), path==='/assistant/drafts' ? 45000 : 15000)
  try {
    const response = await fetch('/api/v1' + path, { ...options, signal: controller.signal,
      headers: { ...options.headers, Authorization: `Bearer ${sentToken}` } })
    const data = await response.json()
    if (sentToken && sentToken !== token.value) throw new Error(SESSION_EXPIRED)
    if (invalidatesSession(response.status, path, sentToken, token.value)) {
      expireSession(sentToken)
      throw new Error(SESSION_EXPIRED)
    }
    if (response.status === 401 && path === '/auth/login') throw new Error('账号或密码错误，请核对后重试。')
    if (!response.ok) throw new Error(`${response.status} · ${data.message ?? '请求失败'}`)
    return data
  } finally { clearTimeout(timeout) }
}
function clearProgress(id:string){ if(id===taskId.value){stop();taskId.value='';task.value=null} }
async function refresh() {
  if (!taskId.value.trim()) return
  try {
    const expected=taskId.value
    const result=await api('/tasks/' + encodeURIComponent(expected.trim()))
    if(expected!==taskId.value)return
    task.value=result
    error.value = ''
    if (task.value && ['ready', 'failed'].includes(task.value.status)) { stop(); materialsVersion.value++ }
  } catch (e) { error.value = String(e); stop() }
}
async function poll() {
  await refresh()
  if (watching.value) timer = setTimeout(poll, 1500)
}
function watch() { stop(); watching.value = true; void poll() }
async function submit() {
  if (!file.value || !token.value.trim()) { error.value = '请先登录并选择文件。'; return }
  if (file.value.size > 20 * 1024 * 1024) { error.value = '文件不能超过20 MiB。'; return }
  busy.value = true; error.value = ''; stop()
  try {
    const form = new FormData(); form.append('file', file.value)
    if (uploadDevice.value) form.append('device_id', uploadDevice.value)
    const data = await api('/materials', { method: 'POST', headers: { 'Idempotency-Key': uploadKey }, body: form })
    uploading.value=false; file.value=null; taskId.value = data.task_id; task.value = null; retryKey = crypto.randomUUID(); materialsVersion.value++; watch()
  } catch (e) { error.value = String(e) } finally { busy.value = false }
}
async function retry() {
  busy.value = true; error.value = ''
  try {
    await api('/tasks/' + encodeURIComponent(taskId.value) + '/retry', {
      method: 'POST', headers: { 'Idempotency-Key': retryKey } })
    retryKey = crypto.randomUUID(); watch()
  } catch (e) { error.value = String(e) } finally { busy.value = false }
}
async function login() {
  busy.value = true; error.value = ''; stop()
  try {
    const result = await api('/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: username.value, password: password.value }) })
    token.value = result.access_token; password.value = ''
  } catch (e) { error.value = String(e) } finally { busy.value = false }
}
function logout() { uploading.value=false; history.replaceState(null,'',location.pathname+location.search); active.value = 'devices'; file.value = null; repairSeed.value = undefined; password.value = ''; stop(); token.value = ''; task.value = null; taskId.value = ''; error.value = '' }
function expireSession(expectedToken: string) {
  if (!expectedToken || token.value !== expectedToken) return
  logout()
  error.value = SESSION_EXPIRED
}
watchValue(token, async (value) => {
  repairSeed.value = undefined
  actor.value = undefined; uploadDevices.value = []; uploadDevice.value = ''
  if (!value) return
  try {
    const who = await api('/auth/me')
    if (token.value !== value) return
    actor.value = who
    const catalog = await api('/devices?limit=100')
    if (token.value === value) uploadDevices.value = catalog.items
  } catch (cause) {
    if (token.value === value) {
      if (!actor.value) logout()
      error.value = String(cause)
    }
  }
})
async function catalogChanged() {
  catalogVersion.value++
  try { uploadDevices.value = (await api('/devices?limit=100')).items }
  catch (cause) { error.value = String(cause) }
}
const active = ref('devices')
const pages = [
  {id:'devices', name:'设备目录', group:'实验室资源', icon:'▦'},
  {id:'materials', name:'资料库', group:'实验室资源', icon:'▤'},
  {id:'engineering', name:'助手与工具', group:'实验室资源', icon:'⚙'},
  {id:'reservations', name:'设备预约', group:'日常工作', icon:'▦'},
  {id:'orders', name:'报修与工单', group:'日常工作', icon:'◇'},
  {id:'qa', name:'资料问答', group:'日常工作', icon:'◌'},
  {id:'draft', name:'草稿助手', group:'日常工作', icon:'✎'}
]
function navigate(id: string) {
  if (id !== 'draft') repairSeed.value = undefined
  if (active.value === 'materials' && active.value !== id) file.value = null
  history.replaceState(null,'','#'+id); active.value = id; window.scrollTo(0, 0) }
function prepareRepair(seed: {device_id:string; text:string}) { repairSeed.value = seed; navigate('draft') }
async function signOut(){
  busy.value=true
  try{await api('/auth/logout',{method:'POST'}); logout()}
  catch(cause){error.value=String(cause)}finally{busy.value=false}
}
onMounted(async()=>{
  try{
    const response=await fetch('/api/v1/auth/session',{headers:{'X-LabMate-Session':'restore'},cache:'no-store'})
    if(response.ok){
      const session=await response.json()
      username.value=session.username
      active.value=pages.find(p=>p.id===location.hash.slice(1))?.id||'devices'
      token.value=session.access_token
    }
  }catch{error.value='暂时无法恢复登录，请重试。'}finally{restoring.value=false}
})
onUnmounted(stop)
</script>
<template>
  <main v-if="!actor" class="gateway">
    <aside class="cover"><div class="brand"><b>∿</b> LabMate</div>
      <div class="cover-title"><small>LABORATORY WORKSPACE</small><h1>实验室<br>设备工作台</h1></div>
      <svg class="trace" viewBox="0 0 600 160" aria-hidden="true"><path d="M0 96 H96 Q108 96 117 87 T140 96 H185 L205 108 L222 20 L238 145 L254 78 L268 96 H330 Q355 96 368 70 T400 96 H600"/></svg>
    </aside>
    <div class="login-panel"><form class="login" @submit.prevent="login"><small>LABMATE / 登录</small><h2>登录工作台</h2><p>使用你的实验室账号登录。</p>
      <label>账号<input required v-model.trim="username" placeholder="请输入账号" autocomplete="username" /></label>
      <label>密码<input required v-model="password" placeholder="请输入密码" type="password" autocomplete="current-password" /></label>
      <p v-if="error" role="alert">{{ error }}</p><button :disabled="restoring || busy || !!token">{{ busy || token ? '正在登录…' : '登录' }}</button>
    </form></div>
  </main>
  <div v-else class="workspace">
    <aside class="sidebar"><div class="brand"><b>∿</b> LabMate</div><nav aria-label="功能导航">
      <div v-for="group in ['实验室资源','日常工作']" :key="group"><small>{{group}}</small>
        <button v-for="page in pages.filter(p=>p.group===group)" :key="page.id" :aria-current="active===page.id?'page':undefined" @click="navigate(page.id)"><span aria-hidden="true">{{page.icon}}</span>{{page.name}}</button>
      </div></nav><div class="account"><strong>{{username}}</strong><small>{{actor.role==='admin'?'实验室管理员':'实验室成员'}}</small><button @click="signOut" :disabled="busy">退出登录</button></div></aside>
    <main class="content"><header>实验室工作台 <span>/</span> {{pages.find(p=>p.id===active)?.name}}</header>
    <Devices v-if="active === 'devices'" :key="token + '-devices'" :api="api" :admin="actor.role === 'admin'" @changed="catalogChanged" />
    <div v-if="active === 'materials'">
    <Materials v-if="token && actor" :key="token + '-materials-' + materialsVersion" :api="api" :admin="actor.role==='admin'" @upload="uploading=true;file=null;uploadDevice='';error=''" @removed="clearProgress" @track="taskId=$event;task=null;watch()" :token="token" @unauthorized="expireSession" />
    <ActionDialog v-if="uploading && actor.role==='admin'" title="上传资料" :busy="busy" @close="uploading=false">
      <p>支持UTF-8 TXT、Markdown、可提取文本的PDF，最大20 MiB。请只使用允许上传的虚构演示资料。</p>
      <label>资料适用设备<select v-model="uploadDevice" :disabled="busy" @change="uploadScopeChanged"><option value="">实验室通用资料</option><option v-for="item in uploadDevices" :key="item.device_id" :value="item.device_id">{{ item.name }}</option></select></label>
      <label>选择文件<input type="file" accept=".txt,.md,.pdf" :disabled="busy" @change="changed" /></label>
      <button :disabled="busy || !file || !token" @click="submit">{{ busy ? '提交中…' : '提交处理' }}</button>
      <p v-if="error" role="alert">{{error}}</p></ActionDialog>
    <section v-if="taskId && actor.role === 'admin'"><h2>资料处理进度</h2>

      <p v-if="watching">正在更新处理进度…</p>
      <dl v-if="task"><dt>当前状态</dt><dd>{{ labels[task.status] ?? task.status }}</dd><dt>处理阶段</dt><dd>{{ task.stage }}</dd><dt>领取 / 自动重试</dt><dd>{{ task.attempts }} / {{ task.retries }}</dd><dt v-if="task.error_code">错误</dt><dd v-if="task.error_code">{{ task.error_code }}</dd></dl>
      <button v-if="task?.status === 'failed'" :disabled="busy" @click="retry">原因修正后重试</button>
      <p v-else-if="!task && !watching">暂无查询结果。</p>
    </section>

    </div>
    <Engineering v-if="active === 'engineering'" :key="token + '-engineering'" :api="api" :admin="actor.role === 'admin'" />
    <Reservations :admin="actor.role==='admin'" v-if="active === 'reservations'" :key="token + catalogVersion" :api="api" />
    <WorkOrders v-if="active === 'orders'" :key="token + '-orders' + catalogVersion" :api="api" :admin="actor?.role === 'admin'" />
    <AssistantDraft v-if="active === 'draft'" :key="token + '-assistant' + catalogVersion" :api="api" :seed="repairSeed" />
    <QuestionAnswer v-if="active === 'qa'" :key="token + '-qa' + catalogVersion" :token="token" :api="api" @repair="prepareRepair" @unauthorized="expireSession" />
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </main>
  </div>
</template>
<style src="./workspace.css"></style>
