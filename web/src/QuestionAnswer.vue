<script setup lang="ts">
import ActionDialog from "./ActionDialog.vue"
import { nextTick, watch, computed, onMounted, onUnmounted, ref } from 'vue'

type MaterialCitation = {source_type?:'material';number?:number;chunk_id:string;version:number;location:string;original_path:string}
type ToolCitation = {source_type:'tool';number:number;name:string;round:number;queried_at:string;request_id:string;data:unknown}
type Citation = MaterialCitation | ToolCitation
const emit = defineEmits<{unauthorized: [expectedToken: string]; repair: [value: {device_id: string; text: string}]}>()
const props = defineProps<{token: string; api: (path: string, options?: RequestInit) => Promise<any>}>()
type Device = {device_id: string; name: string}
type Turn = {id: string; device_id: string | null; question: string; answer: string; citations?: Citation[]; status: string}
const devices = ref<Device[]>([]), device = ref(''), history = ref<Turn[]>([])
const agents=ref<{id:string;name:string;enabled:boolean}[]>([]), agent=ref(''), toolsUsed=ref<string[]>([])
const conversationAgent=ref<string|null>(null),routeInfo=ref(''),evidenceInfo=ref('')
const managed=computed(()=>selectedConversation.value?!!conversationAgent.value:!!agent.value)
const currentAgentName=computed(()=>agents.value.find(a=>a.id===(selectedConversation.value?conversationAgent.value:agent.value))?.name||'设备助手')
const skill = ref('equipment-guide')
const question = ref(''), sections = ref<string[]>([]), citations = ref<Citation[]>([])
const state = ref(''), error = ref(''), busy = ref(false)
const initializing = ref(true)
let controller: AbortController | undefined
let conversation: string | undefined
let conversationKey = crypto.randomUUID()
const conversations = ref<{conversation_id: string; created_at: string}[]>([])
const selectedConversation = ref('')
const nextAgent=ref('')
const choosing=ref(false), currentQuestion=ref(''), context=ref('')
const shownHistory=ref<Turn[]>([]), transcript=ref<HTMLElement>()
const follow=ref(true)
watch(()=>[sections.value.length,currentQuestion.value,shownHistory.value.length],async()=>{
  await nextTick()
  if(follow.value && transcript.value) transcript.value.scrollTop=transcript.value.scrollHeight
})
function rememberConversation(id: string) {
  if(location.hash==='#qa')window.history.replaceState({...window.history.state, conversation:id},'')
}
async function restore() {
  rememberConversation(selectedConversation.value)
  currentQuestion.value=''; shownHistory.value=[]; context.value='';question.value='';device.value=''
  conversation = selectedConversation.value || undefined
  conversationKey = crypto.randomUUID()
  sections.value = []; citations.value = []; history.value = [];routeInfo.value='';evidenceInfo.value='';toolsUsed.value=[];state.value='';error.value=''
  if (conversation) {
    busy.value=true
    try {
      const detail=await props.api('/conversations/'+conversation)
      conversationAgent.value=detail.agent_id
      if(detail.agent_id)agent.value=detail.agent_id
      history.value = (await props.api('/conversations/' + conversation + '/messages')).items
      shownHistory.value=[...history.value].reverse()
      context.value=devices.value.find(d=>d.device_id===history.value[0]?.device_id)?.name||''
    }
    catch { error.value = '历史记录暂不可用。' }
    finally { busy.value=false }
  }
}
function switchAgent(id:string){
  const pending=question.value
  agent.value=id
  newConversation()
  question.value=pending
}
function newConversation(){
  rememberConversation('')
  shownHistory.value=[];currentQuestion.value='';context.value='';device.value='';question.value='';choosing.value=false
  selectedConversation.value='';conversation=undefined;conversationAgent.value=null;conversationKey=crypto.randomUUID()
  sections.value=[];citations.value=[];history.value=[];toolsUsed.value=[];routeInfo.value='';evidenceInfo.value='';state.value='';error.value=''
  if(agent.value && !agents.value.some(a=>a.enabled&&a.id===agent.value))agent.value=''
}
function showMeta(value:any){
  citations.value=value.citations||[]
  routeInfo.value='本轮技能：'+(value.skill_name||'未匹配专用技能')
  const reasons:Record<string,string>={no_bound_materials:'该智能体尚未绑定资料，请管理员勾选资料后保存。',no_ready_materials:'绑定资料尚未就绪或已停用，请检查资料状态。',device_scope_mismatch:'绑定资料属于其他设备，请核对当前设备与资料适用范围。',no_matching_passages:'绑定资料中未找到匹配片段，请核对是否绑定了该设备的使用指导，而非仅预约规则。',safety_filtered:'匹配片段未通过安全检查，请联系管理员核对资料。',safety_redirect:'本轮按安全规则处理。'}
  evidenceInfo.value=value.evidence_state==='tool_only'?'本轮通过实时工具查询，无需绑定设备手册。':value.evidence_state==='ready'?'本轮找到 '+value.evidence_count+' 条授权资料片段。':reasons[value.evidence_state]||''
}

async function ask() {
  const prompt=question.value.trim()
  if(!prompt || busy.value || initializing.value)return
  busy.value=true;error.value=''
  try {
    const result=await props.api('/assistant/resolve-device',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:prompt,context:context.value})})
    if(!result.device_id && result.scope!=='general'){error.value=result.message;busy.value=false;return}
    device.value=result.device_id||'';context.value=result.name||'实验室通用'
  }catch(cause){error.value=String(cause);busy.value=false;return}
  follow.value=true;shownHistory.value=[...history.value].reverse();currentQuestion.value=prompt;question.value=''
  const sentToken = props.token
  sections.value = []; citations.value = []; toolsUsed.value=[];routeInfo.value='';evidenceInfo.value=''; state.value = ''; error.value = ''; busy.value = true
  const current = new AbortController()
  controller = current
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined
  let terminal = false
  try {
    if (!conversation) {
      const created = await props.api('/conversations', {method: 'POST',
        headers: {'Idempotency-Key': conversationKey, 'Content-Type':'application/json'},
        ...(agent.value?{body:JSON.stringify({agent_id:agent.value})}:{})})
      conversation=created.conversation_id;conversationAgent.value=created.agent_id
      rememberConversation(created.conversation_id)
    }
    const response = await fetch('/api/v1/conversations/' + conversation + '/messages', {
      method: 'POST', signal: current.signal,
      headers: {'Authorization': 'Bearer ' + sentToken, 'Content-Type': 'application/json'},
      body: JSON.stringify({question: prompt, device_id: device.value || null, skill: skill.value}),
    })
    if (response.status === 401) emit('unauthorized', sentToken)
    if (!response.ok || !response.body || !response.headers.get('Content-Type')?.startsWith('text/event-stream')) {
      throw new Error('问答服务暂不可用。')
    }
    reader = response.body.getReader()
    const decoder = new TextDecoder()
    let pending = ''
    while (!terminal) {
      const chunk = await reader.read()
      if (chunk.done) break
      pending += decoder.decode(chunk.value, {stream: true})
      let boundary = pending.indexOf('\n\n')
      while (boundary >= 0 && !terminal) {
        const [event, data] = pending.slice(0, boundary).split('\n')
        pending = pending.slice(boundary + 2)
        const value = JSON.parse(data.slice(6))
        switch (event) {
          case 'event: meta': showMeta(value); break
          case 'event: tool': toolsUsed.value.push('第'+value.round+'轮 '+value.name+' · '+(value.status||'调用中')); break
          case 'event: delta': sections.value.push(value.text); break
          case 'event: citations': citations.value = value.items; break
          case 'event: error': error.value = value.message; break
          case 'event: done': terminal = true; state.value = value.status === 'error' ? '问答失败。' : '本轮已结束。'
        }
        boundary = pending.indexOf('\n\n')
      }
    }
    if (!terminal) state.value = '回答未完成，可以重新提问。'
  } catch (cause) {
    state.value = '回答未完成，可以重新提问。'
    if (!current.signal.aborted && cause instanceof Error) error.value = cause.message
  } finally {
    try { await reader?.cancel() } catch { /* Already aborted or closed. */ }
    reader?.releaseLock()
    controller=undefined
    if (conversation) {
      try {
        history.value = (await props.api('/conversations/' + conversation + '/messages')).items
        conversations.value = (await props.api('/conversations')).items
        selectedConversation.value = conversation
      }
      catch { error.value ||= '历史记录暂不可用。' }
    }
    busy.value=false
  }
}

function prepareRepair() {
  const feedback = history.value.filter(t => t.device_id === device.value).slice(0, 3).reverse().map(t => t.question)
  emit('repair', {device_id: device.value, text: (context.value+'：' + currentQuestion.value + '\n用户描述与反馈：' + feedback.join('；')).slice(0, 2000)})
}

async function download(source: Citation) {
  if(source.source_type==='tool')return
  const sentToken = props.token
  if (!/^\/api\/v1\/materials\/[0-9a-f-]+\/versions\/[1-9]\d*\/original$/.test(source.original_path)) return
  try {
    const response = await fetch(source.original_path, {headers: {'Authorization': 'Bearer ' + sentToken}})
    if (response.status === 401) emit('unauthorized', sentToken)
    if (!response.ok) throw new Error('当前无法访问该出处。')
    const suffix = response.headers.get('Content-Disposition')?.match(/filename="material\.(txt|md|pdf)"/)?.[1]
    const url = URL.createObjectURL(await response.blob())
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'material-v' + source.version + (suffix ? '.' + suffix : '')
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (cause) { error.value = String(cause) }
}

onMounted(async () => {
  // Capture only the navigation state that existed when this page mounted.
  // A newly sent question may write a different conversation while awaits run.
  const saved=window.history.state?.conversation
  try {
    agents.value = (await props.api('/agents')).items
    agent.value=agents.value.find(a=>a.enabled)?.id||''
    devices.value = (await props.api('/devices?limit=100')).items
    conversations.value = (await props.api('/conversations')).items
    if(conversations.value.some(c=>c.conversation_id===saved)){
      selectedConversation.value=saved
      await restore()
    }
  }
  catch { error.value = '设备列表暂不可用。' }
  finally { initializing.value=false }
})
onUnmounted(() => controller?.abort())
</script>

<template>
  <section id="qa" class="chat">
    <div class="catalog-head"><h2>资料问答</h2><button class="quiet" :disabled="busy || initializing" @click="nextAgent=selectedConversation?(conversationAgent||''):agent;choosing=true">新建会话</button></div>
    <p v-if="initializing" role="status">正在加载助手与会话…</p>
    <label class="history-picker">当前助手<select aria-label="当前助手" :value="selectedConversation?(conversationAgent||''):agent" :disabled="busy || initializing" @change="switchAgent(($event.target as HTMLSelectElement).value)">
      <option value="">设备助手</option><option v-for="a in agents.filter(a=>a.enabled || a.id===conversationAgent)" :key="a.id" :value="a.id" :disabled="!a.enabled">{{a.name}}</option></select></label>
    <label class="history-picker">会话<select aria-label="会话" v-model="selectedConversation" :disabled="busy || initializing" @change="restore"><option value="">当前新会话</option><option v-for="item in conversations" :key="item.conversation_id" :value="item.conversation_id">{{ new Date(item.created_at).toLocaleString() }}</option></select></label>
    <ActionDialog v-if="choosing" title="新建会话" @close="choosing=false">
      <label>问答助手<select aria-label="问答助手" v-model="nextAgent"><option value="">设备使用指导</option><option v-for="a in agents.filter(a=>a.enabled)" :key="a.id" :value="a.id">{{a.name}}</option></select></label>
      <button @click="agent=nextAgent;newConversation()">开始对话</button>
    </ActionDialog>
    <div class="transcript" ref="transcript" @scroll="follow=!!transcript && transcript.scrollHeight-transcript.scrollTop-transcript.clientHeight<100">
      <div v-if="!shownHistory.length && !currentQuestion" class="chat-welcome"><b>∿</b><h3>想了解哪台设备？</h3><p>可以询问设备的使用方法、操作规程或故障现象。</p></div>
      <div v-for="turn in shownHistory" :key="turn.id" class="turn"><p class="bubble user">{{turn.question}}</p><p class="bubble">{{turn.answer || '本轮未生成回答。'}}</p><small v-if="['error','interrupted'].includes(turn.status)">本轮回答未完成</small>
        <details v-if="turn.citations?.length"><summary>查看出处</summary><div v-for="(source,i) in turn.citations" :key="i">
          <span v-if="source.source_type==='tool'">{{source.name}} · {{new Date(source.queried_at).toLocaleString()}}</span>
          <button v-else class="quiet" @click="download(source)">{{source.location}} · 下载原文 v{{source.version}}</button></div></details>
      </div>
      <div v-if="currentQuestion" class="turn"><p class="bubble user">{{currentQuestion}}</p>
      <small>{{context}} · {{currentAgentName}}</small>
      <p v-if="sections.length" class="bubble">{{sections.join('')}}</p>
      <p v-if="busy" role="status">正在回答…</p>
      <p v-if="evidenceInfo">{{evidenceInfo}}</p><details v-if="routeInfo || toolsUsed.length"><summary>查看回答过程</summary><p>{{routeInfo}}</p><p v-for="(tool,i) in toolsUsed" :key="i">{{tool}}</p></details>
    <ul v-if="citations.length">
      <li v-for="(source,index) in citations" :key="source.source_type==='tool'?'tool-'+source.number:source.chunk_id">
        <template v-if="source.source_type==='tool'">
          工具出处[{{source.number}}]：{{source.name}} · 第{{source.round}}轮 · 查询于{{new Date(source.queried_at).toLocaleString()}}
          <details><summary>查看本次工具查询快照</summary><pre>{{JSON.stringify(source.data,null,2)}}</pre></details>
          <p>这是查询时的状态；正式预约仍需核对草稿并确认。</p>
        </template>
        <template v-else>资料出处[{{source.number||index+1}}]：版本 {{ source.version }} · {{ source.location }}
          <button class="quiet" @click="download(source)">下载出处原文</button>
        </template>
      </li>
    </ul>
      <p v-if="state" role="status">{{ state }}</p>
      <button v-if="device && !busy" class="quiet" @click="prepareRepair">将描述带入报修草稿</button>
      </div>
    </div>
    <form class="composer" @submit.prevent="ask">
      <p v-if="error" role="alert">{{error}}</p>
      <textarea aria-label="设备使用问题" v-model="question" placeholder="描述设备和你想了解的问题…" maxlength="500" required :disabled="busy || initializing" @keydown.enter.exact="!$event.isComposing && ($event.preventDefault(),ask())"/>
      <div><select v-if="!managed" v-model="skill" aria-label="技能" :disabled="busy || initializing"><option value="equipment-guide">使用指导</option><option value="troubleshooting">故障排查</option></select>
      <button v-if="busy && currentQuestion && controller" type="button" @click="controller?.abort()">停止回答</button><button v-else :disabled="busy || initializing || !question.trim()">发送</button></div>
    </form>
  </section>
</template>
