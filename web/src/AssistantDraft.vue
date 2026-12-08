<script setup lang="ts">
import { ref, watch } from 'vue'
const props = defineProps<{api: (path: string, options?: RequestInit) => Promise<any>; seed?: {device_id: string; text: string}}>()
const context=ref('')
const device = ref(''), text = ref(''), message = ref(''), busy = ref(false)
const draft = ref<any>(), editable = ref<any>()
let prepareKey = crypto.randomUUID(), confirmKey = crypto.randomUUID(), lastInput = ''
function post(path: string, body: object, key: string) {
  return props.api(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'Idempotency-Key': key}, body: JSON.stringify(body)})
}
async function prepare() {
  busy.value = true; message.value = ''; draft.value = undefined
  try {
    const result=await props.api('/assistant/resolve-device',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:text.value,context:context.value})})
    if(!result.device_id){message.value=result.message;return}
    device.value=result.device_id
    context.value=result.name
    const input = {device_id: device.value, text: text.value}
    if (JSON.stringify(input) !== lastInput) { prepareKey = crypto.randomUUID(); lastInput = JSON.stringify(input) }
    const reply = await post('/assistant/drafts', input, prepareKey)
    if (reply.status === 'draft') {
      draft.value = reply.draft; editable.value = {...reply.draft.preview}; confirmKey = crypto.randomUUID()
    } else message.value = reply.message
  } catch (error) { message.value = feedback(error) }
  finally { busy.value = false }
}
async function revise() {
  busy.value = true; message.value = ''
  try {
    const p = editable.value
    const path = draft.value.operation === 'create' ? '/reservations' : '/work-orders'
    const body = draft.value.operation === 'create'
      ? {device_id: p.device_id, start_at: p.start_at, end_at: p.end_at}
      : {device_id: p.device_id, symptom: p.symptom, troubleshooting: p.troubleshooting}
    draft.value = await post(path, body, crypto.randomUUID())
    editable.value = {...draft.value.preview}; confirmKey = crypto.randomUUID()
  } catch (error) { message.value = feedback(error) }
  finally { busy.value = false }
}
async function confirm() {
  busy.value = true; message.value = ''
  try {
    await post('/assistant/drafts/' + draft.value.draft_id + '/confirm', {confirmation_token: draft.value.confirmation_token}, confirmKey)
    text.value = ''; context.value = ''; draft.value = undefined; message.value = '操作已提交，可在预约或工单列表查看。'
    lastInput = ''; prepareKey = crypto.randomUUID()
  } catch (error) { message.value = feedback(error) }
  finally { busy.value = false }
}
function feedback(error:unknown){
  const detail=String(error)
  if(detail.includes('reservation_overlap')) return '所选时段已被占用，或设备当前不可预约。请修改描述中的时间或设备后重试。'
  if(detail.includes('device_unavailable')) return '这台设备当前不可预约，请换一台设备。'
  if(detail.includes('invalid_draft_extraction')) return '未能读懂这段描述，请补充预约时间或故障现象后重试。'
  if(detail.includes('model_timeout') || detail.includes('AbortError')) return '整理草稿超时，请稍后重试。'
  if(detail.includes('model_unavailable')) return '草稿助手暂时无法连接模型，请稍后重试。'
  return detail
}
function changed() { draft.value = undefined; message.value='' }
watch(() => props.seed, seed => {
  if (seed) { device.value = seed.device_id; text.value = '请整理报修草稿。'+seed.text; changed() }
}, { immediate: true })
</script>
<template>
  <section>
    <h2>草稿助手</h2>
    <p>请描述日期、起止时间或故障与已做排查。时间按北京时间理解，提交前请核对草稿。</p>
    <form @submit.prevent="prepare">
      <label>描述<textarea v-model.trim="text" placeholder="例如：预约明天下午两点到三点的台式离心机。" required maxlength="2000" :disabled="busy" @input="changed" /></label>
      <button v-if="!draft" :disabled="busy || !text">整理草稿</button>
    </form>
    <template v-if="draft">
      <h3>核对草稿：{{ draft.preview.device_name }}</h3>
      <template v-if="draft.operation === 'create'">
        <p>开始：{{ new Date(draft.preview.start_at).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}) }}（北京时间）</p>
        <p>结束：{{ new Date(draft.preview.end_at).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}) }}（北京时间）</p>
      </template>
      <template v-else>
        <label>故障现象<textarea v-model="editable.symptom" :disabled="busy" /></label>
        <label>已做排查<textarea v-model="editable.troubleshooting" :disabled="busy" /></label>
        <button :disabled="busy" @click="revise">更新草稿</button>
      </template>
      <p>有效至 {{ new Date(draft.expires_at).toLocaleString() }}</p>
      <button :disabled="busy || (draft.operation === 'work_order' && (editable.symptom !== draft.preview.symptom || editable.troubleshooting !== draft.preview.troubleshooting))" @click="confirm">核对无误，确认提交</button>
      <button class="quiet" :disabled="busy" @click="draft = undefined">放弃草稿</button>
    </template>
    <p v-if="message" role="status">{{ message }}</p>
  </section>
</template>
