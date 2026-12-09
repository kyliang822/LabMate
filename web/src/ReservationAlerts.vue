<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import ActionDialog from './ActionDialog.vue'
type Alert = {reservation_id:string; device_name:string; start_at:string; end_at:string}
const props=defineProps<{api:(path:string)=>Promise<any>}>()
const alerts=ref<Alert[]>([]), error=ref('')
const acknowledged=new Set<string>()
let mounted=true, timer:ReturnType<typeof setTimeout>|undefined
function display(value:string){return new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}
function dismiss(){for(const item of alerts.value)acknowledged.add(item.reservation_id);alerts.value=[]}
async function poll(){
  try {
    const result=await props.api('/reservations/alerts')
    if(!mounted)return
    const current=new Set<string>(result.items.map((item:Alert)=>item.reservation_id))
    for(const id of acknowledged)if(!current.has(id))acknowledged.delete(id)
    alerts.value=result.items.filter((item:Alert)=>!acknowledged.has(item.reservation_id))
    error.value=''
  }catch{if(mounted)error.value='预约设备异常提醒暂时无法更新，请稍后查看预约记录。'}
  finally{if(mounted)timer=setTimeout(poll,30000)}
}
onMounted(()=>void poll())
onUnmounted(()=>{mounted=false;clearTimeout(timer)})
</script>
<template>
  <p v-if="error" role="status">{{error}}</p>
  <ActionDialog v-if="alerts.length" title="预约设备异常提醒" :busy="false" @close="dismiss">
    <p>以下预约的设备有未解决报修或已停用，请暂停使用并联系管理员。预约未自动取消；如需取消，请到预约记录核对并确认。</p>
    <ul><li v-for="item in alerts" :key="item.reservation_id"><strong>{{item.device_name}}</strong><p>{{display(item.start_at)}} – {{display(item.end_at)}}（北京时间）</p></li></ul>
    <p>确认仅关闭本次提醒，不代表故障已解决或预约已取消。</p>
    <button @click="dismiss">我已知晓</button>
  </ActionDialog>
</template>
