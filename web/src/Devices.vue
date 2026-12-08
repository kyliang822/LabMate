<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { onMounted, ref } from 'vue'
type Device = {device_id: string; name: string; model: string; location: string; state: string; available: boolean; version: number}
const props = defineProps<{api: (path: string, options?: RequestInit) => Promise<any>; admin: boolean}>()
const emit = defineEmits<{changed: []}>()
const items = ref<Device[]>([]), editing = ref<Device>(), busy = ref(false), message = ref('')
const form = ref({name: '', model: '', location: '', state: 'available'})
const editor = ref(false)
const deleting=ref<Device>(),deleteKey=ref('')
function beginDelete(item:Device){message.value='';deleting.value=item;deleteKey.value=crypto.randomUUID()}
const labels: Record<string,string> = {available: '可用', disabled: '停用', maintenance: '维修中'}
let key = crypto.randomUUID(), previous = ''
async function refresh() {
  try { items.value = (await props.api('/devices?limit=100')).items }
  catch (error) { message.value = String(error) }
}
function edit(item?: Device) {
  deleting.value=undefined
  editing.value = item
  form.value = item ? {name: item.name, model: item.model, location: item.location, state: item.state}
    : {name: '', model: '', location: '', state: 'available'}
  message.value = ''; previous = ''; key = crypto.randomUUID()
}
async function remove(){
  const item=deleting.value;if(!item)return
  busy.value=true;message.value=''
  try{
    await props.api('/devices/'+item.device_id+'?version='+item.version,{method:'DELETE',headers:{'Idempotency-Key':deleteKey.value}})
    edit();await refresh();emit('changed');message.value='设备已删除，历史记录与资料已保留。'
  }catch(error){
    const text=String(error)
    message.value=text.includes('device_has_active_reservations')?'设备仍有未结束的有效预约，请先核查预约，不能直接删除。':text.includes('device_has_open_work_orders')?'设备仍有未关闭工单，请先完成工单处理。':text.includes('device_version_conflict')?'设备已被修改，请刷新列表后重试。':text
  }finally{busy.value=false}
}
async function save() {
  busy.value = true; message.value = ''
  try {
    const body = {...form.value, ...(editing.value ? {version: editing.value.version} : {})}
    const signature = JSON.stringify([editing.value?.device_id, body])
    if (signature !== previous) { key = crypto.randomUUID(); previous = signature }
    const result = await props.api('/devices' + (editing.value ? '/' + editing.value.device_id : ''), {
      method: editing.value ? 'PUT' : 'POST', headers: {'Content-Type': 'application/json', 'Idempotency-Key': key}, body: JSON.stringify(body)})
    edit(); editor.value = false; message.value = result.state !== 'available' && result.future_reservations
      ? `设备已更新，仍有 ${result.future_reservations} 条有效预约，请联系预约者核查；预约未自动取消。` : '设备已保存。'
    await refresh(); emit('changed')
  } catch (error) { message.value = String(error) }
  finally { busy.value = false }
}
onMounted(refresh)
</script>
<template>
  <section aria-label="设备管理">
    <div class="catalog-head"><div><h2>设备目录</h2><p>查看设备位置与使用状态，安排下一次实验。</p></div>
    <button v-if="admin" :disabled="busy" @click="edit(); editor=true">新增设备</button></div>
    <p v-if="!items.length">暂无设备。</p>
    <ul class="equipment-grid"><li v-for="item in items" :key="item.device_id">
      <span class="state" :class="item.state">{{ labels[item.state] }}</span>
      <strong>{{ item.name }}</strong><dl><dt>型号</dt><dd>{{ item.model || '未填写' }}</dd><dt>位置</dt><dd>{{ item.location || '未填写' }}</dd></dl>
      <button v-if="admin" class="quiet" :disabled="busy" @click="edit(item); editor=true">编辑</button>
      <button v-if="admin" class="quiet" :disabled="busy" @click="beginDelete(item)">删除</button>
    </li></ul>
    <p v-if="items.length === 100">当前显示前100台设备。</p>
    <ActionDialog v-if="deleting" title="确认删除设备" :busy="busy" @close="deleting=undefined">
      <p>确认删除设备“{{deleting.name}}”？设备将从目录移除，历史预约、工单和资料保留；有未结束预约或未关闭工单时禁止删除。</p>
      <button :disabled="busy" @click="remove">确认删除设备</button><button class="quiet" :disabled="busy" @click="deleting=undefined">返回，不删除</button>
      <p role="alert" v-if="message">{{message}}</p>
    </ActionDialog>
    <ActionDialog v-if="admin && editor" :title="editing?'编辑设备':'新增设备'" :busy="busy" @close="editor=false">
    <form @submit.prevent="save">

      <label>设备名称<input v-model.trim="form.name" required maxlength="100" :disabled="busy" /></label>
      <label>型号<input v-model.trim="form.model" maxlength="100" :disabled="busy" /></label>
      <label>位置<input v-model.trim="form.location" maxlength="200" :disabled="busy" /></label>
      <label>使用状态<select v-model="form.state" :disabled="busy"><option value="available">可用</option><option value="disabled">停用</option><option value="maintenance">维修中</option></select></label>
      <button :disabled="busy">保存设备</button><button type="button" class="quiet" :disabled="busy" @click="editor=false">取消</button>
    </form><p v-if="message" role="alert">{{message}}</p></ActionDialog>
    <p v-if="!editor && !deleting" role="status">{{ message }}</p>
  </section>
</template>
