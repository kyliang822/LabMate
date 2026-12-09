<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { onMounted, ref } from 'vue'

type Device = {device_id: string; name: string}
type Ticket = {work_order_id: string; device_name: string; symptom: string; troubleshooting: string;
  status: string; version: number; history?: {version: number; to_status: string; details: Record<string, string>}[]}
type Draft = {draft_id: string; confirmation_token: string; expires_at: string;
  preview: {device_name: string; symptom: string; troubleshooting: string}}
const props = defineProps<{api: (path: string, options?: RequestInit) => Promise<any>; admin?: boolean}>()
const composing=ref(false)
const devices = ref<Device[]>([]), tickets = ref<Ticket[]>([])
const selected = ref<Ticket>(), draft = ref<Draft>()
const device = ref(''), symptom = ref(''), troubleshooting = ref('')
const process = ref(''), resolution = ref(''), closing = ref('')
const busy = ref(false), error = ref(''), message = ref('')
const labels: Record<string, string> = {pending: '待处理', in_progress: '处理中', resolved: '已解决', closed: '已关闭'}
const next: Record<string, string> = {pending: 'in_progress', in_progress: 'resolved', resolved: 'closed'}
let signature = '', writeKey = '', confirmationKey = ''

function write(path: string, body: object, method = 'POST') {
  const fingerprint = method + path + JSON.stringify(body)
  if (signature !== fingerprint) {
    signature = fingerprint
    writeKey = crypto.randomUUID()
  }
  return props.api(path, {method, body: JSON.stringify(body),
    headers: {'Content-Type': 'application/json', 'Idempotency-Key': writeKey}})
}

async function run(operation: () => Promise<void>) {
  busy.value = true
  error.value = ''
  try { await operation() } catch (cause) {
    const response = String(cause)
    error.value = response.includes('work_order_version_conflict') ? '工单已被更新，请重新查看后再处理。' : response
  } finally { busy.value = false }
}

async function refresh() { tickets.value = (await props.api('/work-orders')).items }

async function prepare() {
  await run(async () => {
    draft.value = await write('/work-orders', {device_id: device.value, symptom: symptom.value, troubleshooting: troubleshooting.value})
    confirmationKey = crypto.randomUUID()
    message.value = ''
  })
}

function discard() { draft.value = undefined; signature = ''; error.value = '' }

async function submit() {
  const value = draft.value
  if (!value) return
  await run(async () => {
    await props.api('/action-drafts/' + value.draft_id + '/confirm', {method: 'POST',
      body: JSON.stringify({confirmation_token: value.confirmation_token}),
      headers: {'Content-Type': 'application/json', 'Idempotency-Key': confirmationKey}})
    discard(); composing.value=false
    symptom.value = ''; troubleshooting.value = ''; message.value = '报修已提交。'
    await refresh()
  })
}

async function details(id: string) { selected.value = await props.api('/work-orders/' + id) }

async function transition() {
  const ticket = selected.value
  if (!ticket) return
  await run(async () => {
    const status = next[ticket.status]
    const body = {version: ticket.version, status,
      ...(status === 'resolved' ? {process: process.value, resolution: resolution.value} : {}),
      ...(status === 'closed' ? {closing_note: closing.value} : {})}
    await write('/work-orders/' + ticket.work_order_id + '/status', body, 'PATCH')
    message.value = '工单状态已更新。'
    await details(ticket.work_order_id)
    await refresh()
  })
}

onMounted(() => void run(async () => {
  devices.value = (await props.api('/devices')).items
  await refresh()
}))
</script>

<template>
  <section>
    <div class="catalog-head"><div><h2>报修与工单</h2><p>提交故障现象，跟进维修进展。</p></div>
    <button @click="composing=true;error=''">新增报修</button></div>
    <ActionDialog v-if="composing" :title="draft?'确认报修':'新增报修'" :busy="busy" @close="discard();composing=false">
    <div v-if="draft">
      <h3>核对报修草稿</h3>
      <dl>
        <dt>设备</dt><dd>{{ draft.preview.device_name }}</dd>
        <dt>故障现象</dt><dd>{{ draft.preview.symptom }}</dd>
        <dt>已做排查</dt><dd>{{ draft.preview.troubleshooting }}</dd>
        <dt>草稿有效至</dt><dd>{{ new Date(draft.expires_at).toLocaleString() }}</dd>
      </dl>
      <button :disabled="busy" @click="submit">确认提交报修</button>
      <button :disabled="busy" class="quiet" @click="discard">返回修改</button>
    </div>
    <form v-else-if="devices.length" @submit.prevent="prepare">
      <label>报修设备
        <select v-model="device" required>
          <option value="" disabled>请选择</option>
          <option v-for="item in devices" :key="item.device_id" :value="item.device_id">{{ item.name }}</option>
        </select>
      </label>
      <label>故障现象<textarea v-model="symptom" maxlength="2000" required /></label>
      <label>已做排查（可填写尚未排查）<textarea v-model="troubleshooting" maxlength="2000" required /></label>
      <button :disabled="busy">预览报修</button>
    </form>
    <p v-else-if="!busy">暂无可报修设备。</p>
    <p v-if="error" role="alert">{{error}}</p></ActionDialog>
    <h3>工单记录</h3>
    <p v-if="!tickets.length && !busy">暂无工单。</p>
    <ul v-else>
      <li v-for="ticket in tickets" :key="ticket.work_order_id">
        <strong>{{ ticket.device_name }}</strong> <span class="state" :class="{available:ticket.status==='resolved' || ticket.status==='closed'}">{{ labels[ticket.status] }}</span><p>{{ticket.symptom}}</p>
        <button class="quiet" :disabled="busy" @click="run(() => details(ticket.work_order_id))">查看工单</button>
      </li>
    </ul>
    <ActionDialog v-if="selected" title="工单详情" :busy="busy" @close="selected=undefined">
      <h3>{{ selected.device_name }} · {{ labels[selected.status] }}</h3>
      <p>{{ selected.symptom }}</p><p>{{ selected.troubleshooting }}</p>
      <ol><li v-for="entry in selected.history" :key="entry.version">
        {{ labels[entry.to_status] }}
        <span v-for="(text, field) in entry.details" :key="field"> · {{ text }}</span>
      </li></ol>
      <form v-if="admin && next[selected.status]" @submit.prevent="transition">
        <p>仅实验室管理员可处理工单。</p>
        <template v-if="selected.status === 'in_progress'">
          <label>处理过程<textarea v-model="process" maxlength="2000" required /></label>
          <label>解决结果<textarea v-model="resolution" maxlength="2000" required /></label>
        </template>
        <label v-if="selected.status === 'resolved'">关闭说明<textarea v-model="closing" maxlength="2000" required /></label>
        <button :disabled="busy">更新为{{ labels[next[selected.status]] }}</button>
      </form>
      <p v-if="error" role="alert">{{error}}</p></ActionDialog>
    <p v-if="busy" role="status">处理中…</p>
    <p v-else-if="message" role="status">{{ message }}</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </section>
</template>

<style scoped>
select, textarea { display: block; padding: 8px; margin: 8px 0; max-width: 100%; }
textarea { width: 95%; min-height: 4rem; }
</style>
