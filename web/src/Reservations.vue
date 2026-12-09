<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { onMounted, onUnmounted, ref } from 'vue'

type Device = {device_id: string; name: string; available: boolean}
type Booking = {reservation_id: string; device_id: string; device_name: string; start_at: string; end_at: string; status: string; display_status?: string}
type Draft = {
  draft_id: string; confirmation_token: string; expires_at: string; operation: 'create' | 'cancel'
  preview: {device_name: string; start_at: string; end_at: string; reason?: string}
}
const props = defineProps<{admin:boolean; api: (path: string, options?: RequestInit) => Promise<any>}>()
const cancelling=ref<Booking>()
const composing=ref(false), viewingDay=ref(false)
const devices = ref<Device[]>([]), bookings = ref<Booking[]>([])
const day = ref(''), occupied = ref<{start_at: string; end_at: string}[]>([]), calendarLoaded = ref(false)
const device = ref(''), start = ref(''), end = ref(''), reason = ref('')
const preview = ref<Draft>(), status = ref(''), error = ref(''), busy = ref(false)
let prepareKey = crypto.randomUUID(), confirmKey = crypto.randomUUID()
let previousRequest = ''

function display(value: string) { return new Date(value).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}) }

async function refresh() {
  const [catalog, result] = await Promise.all([props.api('/devices'), props.api('/reservations')])
  devices.value = catalog.items
  bookings.value = result.items
}

async function run(operation: () => Promise<void>) {
  error.value = ''
  busy.value = true
  try { await operation() }
  catch (cause) {
    const message = String(cause)
    if (message.includes('reservation_overlap')) error.value = '所选时段已被占用，请返回并选择其他时段。'
    else if (message.includes('cancellation_reason_required')) error.value = '管理员取消须填写原因。'
    else error.value = message
  } finally { busy.value = false }
}

function post(path: string, body: object, key: string) {
  return props.api(path, { method: 'POST', headers: {'Content-Type': 'application/json', 'Idempotency-Key': key},
    body: JSON.stringify(body) })
}

async function prepare(booking?: Booking) {
  await run(async () => {
    const path = booking ? '/reservations/' + booking.reservation_id + '/cancel' : '/reservations'
    const payload = booking ? {reason: reason.value.trim() || null}
      : {device_id: device.value, start_at: new Date(start.value + '+08:00').toISOString(), end_at: new Date(end.value + '+08:00').toISOString()}
    const signature = path + JSON.stringify(payload)
    if (signature !== previousRequest) {
      prepareKey = crypto.randomUUID()
      previousRequest = signature
    }
    preview.value = await post(path, payload, prepareKey)
    confirmKey = crypto.randomUUID()
    status.value = ''
  })
}

async function checkAvailability() {
  await run(async () => {
    const params = new URLSearchParams({start_at: new Date(start.value + '+08:00').toISOString(), end_at: new Date(end.value + '+08:00').toISOString()})
    const result = await props.api('/devices/' + device.value + '/availability?' + params)
    status.value = result.available ? '查询时该时段可用，确认预约时将重新检查。' : '该时段已占用或设备不可用。'
  })
}

async function loadDay() {
  await run(async () => {
    const start = new Date(day.value + 'T00:00:00+08:00')
    const end = new Date(start.getTime() + 86400000)
    const params = new URLSearchParams({start_at: start.toISOString(), end_at: end.toISOString()})
    occupied.value = (await props.api('/devices/' + device.value + '/schedule?' + params)).items
    calendarLoaded.value = true
  })
}

function discard() {
  preview.value = undefined
  previousRequest = ''
  error.value = ''
}

async function confirm() {
  const draft = preview.value
  if (!draft) return
  await run(async () => {
    await post('/action-drafts/' + draft.draft_id + '/confirm', {confirmation_token: draft.confirmation_token}, confirmKey)
    discard(); composing.value=false; cancelling.value=undefined
    status.value = draft.operation === 'create' ? '预约已创建。' : '预约已取消。'
    await refresh()
  })
}

let refreshTimer: ReturnType<typeof setTimeout> | undefined
let mounted = true
async function pollBookings() {
  await run(refresh)
  if (mounted) refreshTimer = setTimeout(pollBookings, 30000)
}
onMounted(() => void pollBookings())
onUnmounted(() => { mounted = false; clearTimeout(refreshTimer) })
const bookingLabels: Record<string, string> = {active:'有效', cancelled:'已取消', ended:'已结束', affected:'设备异常，预约受影响'}
</script>

<template>
  <section>
    <div class="catalog-head"><div><h2>设备预约</h2><p>查阅占用时段，安排设备使用时间。</p></div><div><button class="quiet" @click="viewingDay=true;calendarLoaded=false;error=''">查看占用</button>
    <button @click="composing=true;error='';status=''">新增预约</button></div></div>
    <ActionDialog v-if="composing || preview || cancelling" :title="preview?'核对预约操作':cancelling?'取消预约':'新增预约'" :busy="busy" @close="discard();composing=false;cancelling=undefined">
    <template v-if="preview">
      <h3>{{ preview.operation === 'create' ? '核对预约草稿' : '核对取消草稿' }}</h3>
      <dl>
        <dt>设备</dt><dd>{{ preview.preview.device_name }}</dd>
        <dt>开始</dt><dd>{{ display(preview.preview.start_at) }}</dd>
        <dt>结束</dt><dd>{{ display(preview.preview.end_at) }}</dd>
        <dt v-if="preview.preview.reason">取消原因</dt><dd v-if="preview.preview.reason">{{ preview.preview.reason }}</dd>
        <dt>草稿有效至</dt><dd>{{ display(preview.expires_at) }}</dd>
      </dl>
      <div class="actions">
        <button :disabled="busy" @click="confirm">确认{{ preview.operation === 'create' ? '预约' : '取消' }}</button>
        <button class="quiet" :disabled="busy" @click="discard">返回</button>
      </div>
    </template>
    <form v-else-if="cancelling" @submit.prevent="prepare(cancelling)">
      <strong>{{cancelling.device_name}}</strong><p>{{display(cancelling.start_at)}} – {{display(cancelling.end_at)}}</p>
      <label>{{admin?'取消原因（管理员必填）':'取消原因（选填）'}}<textarea v-model.trim="reason" maxlength="500" :required="admin" :disabled="busy" /></label>
      <button :disabled="busy || (admin && !reason)">预览取消</button>
    </form>
    <template v-else>
      <p v-if="!devices.some(item => item.available)">当前没有可预约设备。</p>
      <form v-else @submit.prevent="prepare()">
        <label>设备
          <select v-model="device" required @change="calendarLoaded = false">
            <option value="" disabled>请选择</option>
            <option v-for="item in devices" :key="item.device_id" :value="item.device_id" :disabled="!item.available">{{ item.name }}</option>
          </select>
        </label>
        <label>开始（北京时间）<input v-model="start" type="datetime-local" required /></label>
        <label>结束（北京时间）<input v-model="end" type="datetime-local" required /></label>
        <button :disabled="busy">预览预约</button>
      <button type="button" :disabled="busy || !device || !start || !end" @click="checkAvailability">查询所选时段</button>
      </form>
    </template>
      <p v-if="status" role="status">{{status}}</p><p v-if="error" role="alert">{{error}}</p>
    </ActionDialog>
    <ActionDialog v-if="viewingDay" title="设备占用日历" :busy="busy" @close="viewingDay=false">
      <label>设备<select v-model="device" @change="calendarLoaded=false"><option value="" disabled>请选择设备</option><option v-for="d in devices" :key="d.device_id" :value="d.device_id">{{d.name}}</option></select></label>
      <p>按北京时间显示当天已占用的时段。</p>
      <label>查询日期<input v-model="day" type="date" @change="calendarLoaded = false" /></label>
      <button :disabled="busy || !device || !day" @click="loadDay">查看当天占用</button>
      <ul v-if="calendarLoaded && occupied.length"><li v-for="slot in occupied" :key="slot.start_at">{{ display(slot.start_at) }} – {{ display(slot.end_at) }} · 已占用</li></ul>
      <p v-else-if="calendarLoaded">当天暂无有效预约，设备可用状态请同时核对。</p>
<p v-if="error" role="alert">{{error}}</p></ActionDialog>
      <h3>预约记录</h3>
      <p v-if="!bookings.length && !busy">暂无预约。</p>

      <ul v-if="bookings.length">
        <li v-for="item in bookings" :key="item.reservation_id">
          <strong>{{item.device_name}}</strong> <span class="state" :class="{available:(item.display_status || item.status)==='active'}">{{bookingLabels[item.display_status || item.status] || item.status}}</span><p>{{ display(item.start_at) }} – {{ display(item.end_at) }}</p>
          <p v-if="item.display_status==='affected'" role="status">设备有未解决报修或已停用，请暂停使用并联系管理员。预约尚未自动取消。</p>
          <button v-if="item.status === 'active' && new Date(item.start_at).getTime() > Date.now()"
            class="quiet" :disabled="busy" @click="cancelling=item;reason='';error='';status=''">取消</button>
        </li>
      </ul>

    <p v-if="busy" role="status">处理中…</p>
    <p v-else-if="status && !composing && !preview" role="status">{{ status }}</p>
    <p v-if="error && !composing && !preview" role="alert" class="error">{{ error }}</p>
  </section>
</template>

<style scoped>
select { display: block; margin: 8px 0; padding: 8px; max-width: 100%; }
</style>
