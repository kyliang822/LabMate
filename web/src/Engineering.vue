<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { computed, onMounted, ref } from 'vue'
const props=defineProps<{api:(path:string,options?:RequestInit)=>Promise<any>; admin:boolean}>()
const agents=ref<any[]>([]),skills=ref<any[]>([]),materials=ref<any[]>([]),servers=ref<any[]>([]),audit=ref<any[]>([])
const editing=ref('')
const readyMaterials=computed(()=>materials.value.filter(m=>m.ready))
const toolList=ref<any[]>([]),toolServer=ref(''),error=ref(''),notice=ref(''),busy=ref(false),selected=ref(''),agentVersion=ref(1)
const emptyAgent=()=>({name:'',role_prompt:'',enabled:true,skill_ids:[] as string[],material_ids:[] as string[]})
const form=ref(emptyAgent())
const defaultSkill='名称：设备使用指导\n适用条件：使用,操作,就绪\n启用：是\n工具：\n\n依据当前绑定资料回答，说明注意事项与出处。'
const skillSource=ref(defaultSkill),selectedSkill=ref(''),skillVersion=ref(1)
const commandKeys=new Map<string,string>()
const server=ref({name:'lab-tools',url:'http://mcp:8001/mcp',secret_env:'LABMATE_MCP_SERVICE_KEY'})
function usageText(value:unknown){return JSON.stringify(value)}
function materialName(m:any){return (m.name||'未命名资料')+' · '+m.device_name+' · v'+m.version}
function newAgent(){selected.value='';agentVersion.value=1;form.value=emptyAgent();notice.value='正在新增智能体，尚未绑定任何技能或资料。'}
function newSkill(){selectedSkill.value='';skillVersion.value=1;skillSource.value=defaultSkill}
async function load(){
 const [a,s,m,l]=await Promise.all([props.api('/agents'),props.api('/skills'),props.api('/materials?limit=100'),props.api('/audit')])
 agents.value=a.items;skills.value=s.items;materials.value=m.items;audit.value=l.items
 if(props.admin)servers.value=(await props.api('/mcp/servers')).items
}
async function run(action:()=>Promise<void>){busy.value=true;error.value='';try{await action()}catch(e){error.value=String(e)}finally{busy.value=false}}
async function post(path:string,body?:object,method='POST'){
 const signature=method+path+JSON.stringify(body)
 if(!commandKeys.has(signature)){if(commandKeys.size>100)commandKeys.clear();commandKeys.set(signature,crypto.randomUUID())}
 const result=await props.api(path,{method,headers:{'Content-Type':'application/json','Idempotency-Key':commandKeys.get(signature)!},...(body?{body:JSON.stringify(body)}:{})})
 commandKeys.delete(signature)
 return result
}
async function editAgent(id:string){await run(async()=>{
 const a=await props.api('/agents/'+id);selected.value=id;agentVersion.value=a.version
 form.value={name:a.name,role_prompt:a.role_prompt,enabled:a.enabled,skill_ids:[...a.skill_ids],material_ids:[...a.material_ids]}
 editing.value='agent';notice.value='正在编辑 '+a.name+'；勾选变化需点击保存才生效。'
})}
async function saveAgent(){await run(async()=>{
 const name=form.value.name
 await post('/agents'+(selected.value?'/'+selected.value:''),{...form.value,...(selected.value?{version:agentVersion.value}:{})},selected.value?'PUT':'POST')
 selected.value='';agentVersion.value=1;form.value=emptyAgent();editing.value='';await load();notice.value='已保存智能体“'+name+'”及其绑定。'
})}
async function chooseSkill(){if(!selectedSkill.value){newSkill();return}const s=skills.value.find(s=>s.id===selectedSkill.value);if(s){skillSource.value=s.source;skillVersion.value=s.version}}
async function saveSkill(){await run(async()=>{
 await post('/skills'+(selectedSkill.value?'/'+selectedSkill.value:''),{source:skillSource.value,...(selectedSkill.value?{version:skillVersion.value}:{})},selectedSkill.value?'PUT':'POST')
 newSkill();editing.value='';await load();notice.value='技能已保存，未自动绑定到任何智能体。请在智能体中勾选后保存。'
})}
async function loadTools(id:string){const s=await props.api('/mcp/servers/'+id);toolList.value=s.tools;toolServer.value=s.name}
async function importSkill(event:Event){const f=(event.target as HTMLInputElement).files?.[0];if(!f)return;if(f.size>32768){error.value='技能文件过大';return}try{skillSource.value=await f.text();selectedSkill.value=''}catch{error.value='读取技能文件失败'}}
async function serverAction(id:string,action:string){await run(async()=>{await post('/mcp/servers/'+id+'/'+action);await load();await loadTools(id)})}
onMounted(()=>run(load))
</script>
<template>
<section id="engineering" aria-label="智能体与工具管理">
<h2>助手与工具</h2><p v-if="notice" role="status">{{notice}}</p><p v-if="error" role="alert">{{error}}</p>
<h3>智能体列表</h3>
<p v-if="!agents.length">尚未创建智能体。</p>
<ul><li v-for="a in agents" :key="a.id"><strong>{{a.name}}</strong><span v-if="admin"> · {{a.enabled?'启用':'停用'}} · {{a.skill_count}}项技能 / {{a.material_count}}份资料</span>
<button v-if="admin" :disabled="busy" class="quiet" @click="editAgent(a.id)">编辑</button></li></ul>
<template v-if="admin">
<button :disabled="busy" @click="newAgent();editing='agent'">新增智能体</button>
<h3>工具连接</h3><button @click="editing='server'">新增连接</button>
<ActionDialog v-if="editing==='server'" title="新增工具连接" :busy="busy" @close="editing=''"><label>服务器名称<input v-model="server.name" /></label><label>内部地址<input v-model="server.url" /></label><label>密钥环境变量名称<input v-model="server.secret_env" /></label>
<p>这里只填变量名，不填写密钥值。地址须同时匹配运维配置的主机和完整URL白名单。</p>
<button :disabled="busy" @click="run(async()=>{await post('/mcp/servers',server);editing='';await load()})">登记服务器</button><p v-if="error" role="alert">{{error}}</p></ActionDialog>
<ul><li v-for="s in servers" :key="s.id">{{s.name}} · {{s.connected?'已连接':'未连接'}} · {{s.has_token?'已配密钥':'缺少密钥'}}
<button :disabled="busy" @click="serverAction(s.id,'connect')">连接并发现</button><button :disabled="busy" class="quiet" @click="serverAction(s.id,'disconnect')">断开并清空工具</button><button :disabled="busy" class="quiet" @click="run(()=>loadTools(s.id))">查看工具清单</button></li></ul>
<h4 v-if="toolServer">{{toolServer}} 的工具清单</h4><ul><li v-for="t in toolList" :key="t.name">{{t.name}} · {{t.description}}</li></ul>
<h3>技能库</h3><button @click="newSkill();editing='skill'">新增技能</button>
<ul><li v-for="skill in skills" :key="skill.id">{{skill.name}} <button class="quiet" @click="selectedSkill=skill.id;chooseSkill();editing='skill'">编辑</button></li></ul>
<ActionDialog v-if="editing==='skill'" :title="selectedSkill?'编辑技能':'新增技能'" :busy="busy" @close="editing=''">
<label>选择本机技能文件<input type="file" accept=".txt,.md" :disabled="busy" @change="importSkill" /></label>
<label>技能文件内容<textarea v-model="skillSource" maxlength="8000" :disabled="busy" /></label><button :disabled="busy" @click="saveSkill">保存技能</button>
<button v-if="selectedSkill" :disabled="busy" class="quiet" @click="run(async()=>{await post('/skills/'+selectedSkill,undefined,'DELETE');newSkill();editing='';await load();form.skill_ids=form.skill_ids.filter(id=>skills.some(s=>s.id===id));notice='技能已删除并解除绑定。'})">删除所选技能并解除绑定</button>
<p v-if="error" role="alert">{{error}}</p></ActionDialog>
<ActionDialog v-if="editing==='agent'" :title="selected?'编辑智能体':'新增智能体'" :busy="busy" @close="editing=''">
<label>智能体名称<input v-model.trim="form.name" maxlength="64" :disabled="busy" /></label>
<label>角色提示词（留空使用默认）<textarea v-model="form.role_prompt" maxlength="2000" :disabled="busy" /></label>
<label class="check-row"><input v-model="form.enabled" type="checkbox" :disabled="busy" />允许新会话选择</label>
<fieldset :disabled="busy" aria-label="绑定技能"><legend>绑定技能（已选{{form.skill_ids.length}}项）</legend>
<p v-if="!skills.length">请先保存技能，再在这里勾选。</p>
<label v-for="s in skills" :key="s.id" class="check-row"><input v-model="form.skill_ids" type="checkbox" :value="s.id" :aria-label="'绑定技能：'+s.name" />{{s.name}} · {{s.enabled?'启用':'停用'}}</label>
<button type="button" class="quiet" @click="form.skill_ids=[]">清空技能绑定</button>
</fieldset>
<fieldset :disabled="busy" aria-label="绑定已就绪资料"><legend>绑定已就绪资料（已选{{form.material_ids.length}}份）</legend>
<p v-if="!readyMaterials.length">没有可绑定的已就绪资料，请检查“已上传资料”中的处理状态。</p>
<label v-for="m in readyMaterials" :key="m.material_id" class="check-row"><input v-model="form.material_ids" type="checkbox" :value="m.material_id" :aria-label="'绑定资料：'+m.material_id" />{{materialName(m)}}</label>
<p v-for="id in form.material_ids.filter(id=>!readyMaterials.some(m=>m.material_id===id))" :key="id">已绑定资料当前不可用 <button type="button" class="quiet" @click="form.material_ids=form.material_ids.filter(v=>v!==id)">解除此资料</button></p>
<button type="button" class="quiet" @click="form.material_ids=[]">清空资料绑定</button>
</fieldset>
<p>勾选表示绑定，取消勾选表示解除；仅点击“保存智能体与绑定”后生效。资料必须匹配问答所选设备，或为实验室通用资料。</p>
<button :disabled="busy || !form.name" @click="saveAgent">保存智能体与绑定</button>
<button :disabled="busy" class="quiet" @click="editing=''">取消</button><p v-if="error" role="alert">{{error}}</p></ActionDialog>
</template>
<h3>我的调用与审计记录</h3><ul><li v-for="r in audit" :key="r.id">{{new Date(r.occurred_at).toLocaleString()}} · {{r.action}} · {{r.result}} · {{r.duration_ms}}ms · 轮次{{r.round??'-'}} · 用量{{usageText(r.usage)}}</li></ul>
</section>
</template>
<style scoped>
fieldset{border:1px solid #b9c7bf;border-radius:6px;margin:16px 0;padding:12px}.check-row{display:flex;align-items:flex-start;gap:8px;font-weight:400;margin:10px 0;overflow-wrap:anywhere}.check-row input[type=checkbox]{display:inline-block;width:auto;flex-shrink:0;margin:5px 0}legend{font-weight:600}
</style>
