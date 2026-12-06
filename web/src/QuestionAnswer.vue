<script setup lang="ts">
import { onUnmounted, ref } from 'vue'

type Citation = {chunk_id: string; version: number; location: string; original_path: string}
const props = defineProps<{token: string; api: (path: string, options?: RequestInit) => Promise<any>}>()
const question = ref(''), sections = ref<string[]>([]), citations = ref<Citation[]>([])
const state = ref(''), error = ref(''), busy = ref(false)
let controller: AbortController | undefined
let conversation: string | undefined
const conversationKey = crypto.randomUUID()

async function ask() {
  sections.value = []; citations.value = []; state.value = ''; error.value = ''; busy.value = true
  const current = new AbortController()
  controller = current
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined
  let terminal = false
  try {
    if (!conversation) {
      conversation = (await props.api('/conversations', {method: 'POST',
        headers: {'Idempotency-Key': conversationKey}})).conversation_id
    }
    const response = await fetch('/api/v1/conversations/' + conversation + '/messages', {
      method: 'POST', signal: current.signal,
      headers: {'Authorization': 'Bearer ' + props.token, 'Content-Type': 'application/json'},
      body: JSON.stringify({question: question.value}),
    })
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
    busy.value = false
  }
}

async function download(source: Citation) {
  if (!/^\/api\/v1\/materials\/[0-9a-f-]+\/versions\/[1-9]\d*\/original$/.test(source.original_path)) return
  try {
    const response = await fetch(source.original_path, {headers: {'Authorization': 'Bearer ' + props.token}})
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

onUnmounted(() => controller?.abort())
</script>

<template>
  <section>
    <h2>资料问答</h2>
    <form @submit.prevent="ask">
      <label>设备使用问题<input v-model.trim="question" maxlength="500" required :disabled="busy" /></label>
      <button :disabled="busy || !question">提问</button>
      <button v-if="busy" type="button" class="quiet" @click="controller?.abort()">停止回答</button>
    </form>
    <p v-if="busy" role="status">正在查找授权资料…</p>
    <p v-for="(section, index) in sections" :key="index">{{ section }}</p>
    <ul v-if="citations.length">
      <li v-for="source in citations" :key="source.chunk_id">
        版本 {{ source.version }} · {{ source.location }}
        <button class="quiet" @click="download(source)">下载出处原文</button>
      </li>
    </ul>
    <p v-if="state" role="status">{{ state }}</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </section>
</template>
