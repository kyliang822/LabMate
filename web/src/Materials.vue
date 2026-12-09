<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { onMounted, onUnmounted, ref } from 'vue'
const props=defineProps<{api:(path:string,options?:RequestInit)=>Promise<any>;admin:boolean;token:string}>()
const emit=defineEmits<{unauthorized:[expectedToken:string];upload:[];removed:[taskId:string]}>()
const items=ref<any[]>([]),busy=ref(false),error=ref('')
const labels:Record<string,string>={queued:'排队中',processing:'处理中',ready:'已就绪',failed:'失败'}
async function refresh(){busy.value=true;error.value='';try{items.value=(await props.api('/materials?limit=100')).items}catch(e){error.value=String(e)}finally{busy.value=false}}
async function download(m:any){
 busy.value=true;error.value='';const sentToken=props.token
 try{
  const r=await fetch('/api/v1/materials/'+m.material_id+'/versions/'+m.version+'/original',{headers:{Authorization:'Bearer '+sentToken}})
  if(r.status===401)emit('unauthorized',sentToken)
  if(!r.ok)throw new Error('原文暂不可用，请确认登录和资料状态。')
  const url=URL.createObjectURL(await r.blob()),a=document.createElement('a')
  a.href=url;a.download=m.name||'material-v'+m.version+'.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
 }catch(e){error.value=String(e)}finally{busy.value=false}
}
const removing=ref<any>()
async function remove(){
 busy.value=true;error.value=''
 try{
   await props.api('/materials/'+removing.value.material_id,{method:'DELETE'})
   emit('removed',removing.value.task_id)
   removing.value=undefined
   await refresh()
 }catch(e){error.value=String(e)}finally{busy.value=false}
}
let alive=true, timer:ReturnType<typeof setTimeout>|undefined
async function poll(){await refresh();if(alive)timer=setTimeout(poll,5000)}
const retryKeys=new Map<string,string>()
async function retry(m:any){
 busy.value=true;error.value=''
 try{if(!retryKeys.has(m.task_id))retryKeys.set(m.task_id,crypto.randomUUID());await props.api('/tasks/'+m.task_id+'/retry',{method:'POST',headers:{'Idempotency-Key':retryKeys.get(m.task_id)!}});retryKeys.delete(m.task_id);await refresh()}
 catch(e){error.value=String(e)}finally{busy.value=false}
}
onMounted(()=>void poll())
onUnmounted(()=>{alive=false;clearTimeout(timer)})
</script>
<template>
<section id="materials" aria-label="资料目录">
<div class="catalog-head"><div><h2>资料库</h2><p>设备手册、操作规程与实验室通用资料。</p></div><button v-if="admin" @click="emit('upload')">上传资料</button></div>
<p v-if="busy">正在读取资料…</p><p v-else-if="!items.length">当前实验室暂无上传资料。</p>
<ul><li v-for="m in items" :key="m.material_id">
<strong>{{m.latest_name||m.name||'未命名资料'}}</strong>
<p>适用设备：{{m.device_name}} · 最新上传 v{{m.latest_version}} · {{labels[m.status]||'状态待核对'}}<span v-if="m.error_code"> · {{m.error_code}}</span></p>
<p v-if="m.ready">当前可检索/绑定版本：v{{m.version}}</p><p v-else>尚未就绪，不能用于问答或绑定。</p>
<details v-if="m.preview"><summary>查看已就绪资料摘要</summary><p class="preview">{{m.preview}}</p></details>
<button v-if="m.ready" :disabled="busy" class="quiet" @click="download(m)">下载资料原文 v{{m.version}}</button>
<button v-if="admin" class="quiet" @click="removing=m;error=''">删除</button>
<button v-if="admin && m.own_task && m.status==='failed'" :disabled="busy" class="quiet" @click="retry(m)">重试处理</button>
</li></ul>
<ActionDialog v-if="removing" title="删除资料" :busy="busy" @close="removing=undefined">
<p>删除《{{removing.latest_name||removing.name||'未命名资料'}}》后，新问答将无法检索它。历史出处仍可按权限核对。</p>
<p v-if="error" role="alert">{{error}}</p><button @click="remove" :disabled="busy">确认删除</button></ActionDialog>
<p v-if="items.length===100">当前显示最近100份资料。</p>
<p v-if="error" role="alert">{{error}}</p>
</section>
</template>
<style scoped>.preview{white-space:pre-wrap}li{overflow-wrap:anywhere}</style>
