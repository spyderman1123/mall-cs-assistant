<script setup>
/**
 * 店铺客服浮窗：直接丢进 mall-frontend 的 App.vue 里即可。
 *
 *   import ChatWidget from '@/components/ChatWidget.vue'
 *   <ChatWidget api-base="http://127.0.0.1:8000" />
 *
 * 线上把 api-base 换成域名，并在后端 CORS_ORIGINS 里加上你的前端域名。
 */
import { nextTick, ref } from 'vue'

const props = defineProps({
  apiBase: { type: String, default: '' },
  title: { type: String, default: '在线客服' },
  placeholder: { type: String, default: '商品、发货、退换货都可以问我' },
})

const open = ref(false)
const draft = ref('')
const sending = ref(false)
const messages = ref([
  { role: 'bot', text: '你好，我是云杉家居的客服，有什么可以帮你？', citations: [] },
])
const listEl = ref(null)
let sessionId = null

function scrollToBottom() {
  nextTick(() => {
    if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
  })
}

function parseChunk(raw, handlers) {
  let event = 'message'
  let data = {}
  for (const line of raw.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) {
      try { data = JSON.parse(line.slice(5).trim()) } catch { data = {} }
    }
  }
  handlers[event]?.(data)
}

async function send() {
  const text = draft.value.trim()
  if (!text || sending.value) return

  messages.value.push({ role: 'user', text, citations: [] })
  const bot = { role: 'bot', text: '', citations: [], tools: [], typing: true }
  messages.value.push(bot)

  draft.value = ''
  sending.value = true
  scrollToBottom()

  try {
    const resp = await fetch(`${props.apiBase}/api/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, session_id: sessionId }),
    })

    if (resp.status === 429) {
      bot.text = '问得有点快，等一分钟再试～'
      return
    }
    if (!resp.ok || !resp.body) {
      bot.text = `服务暂时不可用（${resp.status}）`
      return
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let idx
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        const raw = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 2)
        parseChunk(raw, {
          open: (d) => { sessionId = d.session_id },
          meta: (d) => { bot.citations = d.citations || [] },
          tool: (d) => { bot.tools.push(`${d.name}(${JSON.stringify(d.arguments)})`) },
          delta: (d) => { bot.text += d.text; scrollToBottom() },
          done: () => { bot.typing = false },
          error: (d) => { bot.typing = false; bot.text = `出错了：${d.message}` },
        })
      }
    }
  } catch (err) {
    bot.text = `网络异常：${err.message}`
  } finally {
    bot.typing = false
    sending.value = false
    scrollToBottom()
  }
}
</script>

<template>
  <div class="cs-root">
    <transition name="cs-fade">
      <div v-if="open" class="cs-panel">
        <header class="cs-head">
          <span class="cs-dot" />
          <strong>{{ title }}</strong>
          <button class="cs-close" @click="open = false">✕</button>
        </header>

        <div ref="listEl" class="cs-list">
          <div v-for="(m, i) in messages" :key="i" class="cs-msg" :class="m.role">
            <span>{{ m.text }}</span>
            <span v-if="m.typing" class="cs-cursor">▍</span>
            <div v-if="m.tools?.length" class="cs-tools">{{ m.tools.join(' · ') }}</div>
            <div v-if="m.citations?.length" class="cs-chips">
              <span v-for="c in m.citations" :key="c.source" class="cs-chip" :title="c.snippet">
                {{ c.source }}
              </span>
            </div>
          </div>
        </div>

        <div class="cs-input">
          <textarea
            v-model="draft"
            :placeholder="placeholder"
            rows="1"
            @keydown.enter.exact.prevent="send"
          />
          <button :disabled="sending" @click="send">发送</button>
        </div>
      </div>
    </transition>

    <button v-if="!open" class="cs-fab" @click="open = true">💬</button>
  </div>
</template>

<style scoped>
.cs-root { position: fixed; right: 24px; bottom: 24px; z-index: 9999; }
.cs-fab {
  width: 56px; height: 56px; border-radius: 50%; border: 0; cursor: pointer;
  background: #2f6f4f; color: #fff; font-size: 22px;
  box-shadow: 0 10px 28px rgba(47, 111, 79, .35);
}
.cs-panel {
  width: 360px; height: 520px; background: #fff; border-radius: 16px;
  display: flex; flex-direction: column; overflow: hidden;
  box-shadow: 0 24px 60px rgba(40, 35, 25, .18);
}
.cs-head {
  display: flex; align-items: center; gap: 8px; padding: 14px 16px;
  border-bottom: 1px solid #eeece7; font-size: 14px;
}
.cs-dot { width: 8px; height: 8px; border-radius: 50%; background: #3fa76f; }
.cs-close { margin-left: auto; border: 0; background: none; cursor: pointer; color: #999; }
.cs-list { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
.cs-msg {
  max-width: 84%; padding: 9px 13px; border-radius: 13px; font-size: 14px; line-height: 1.6;
  white-space: pre-wrap; word-break: break-word;
}
.cs-msg.user { align-self: flex-end; background: #2f6f4f; color: #fff; }
.cs-msg.bot { align-self: flex-start; background: #f4f2ed; }
.cs-cursor { color: #2f6f4f; animation: cs-blink 1s steps(2) infinite; }
@keyframes cs-blink { 50% { opacity: 0 } }
.cs-tools { margin-top: 6px; font-size: 11px; color: #999; font-family: monospace; }
.cs-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 7px; }
.cs-chip {
  font-size: 11px; padding: 1px 8px; border-radius: 999px; color: #2f6f4f;
  background: rgba(47, 111, 79, .08); border: 1px solid rgba(47, 111, 79, .18);
}
.cs-input {
  display: flex; gap: 8px; padding: 12px; border-top: 1px solid #eeece7;
}
.cs-input textarea {
  flex: 1; resize: none; border: 1px solid #e8e6e1; border-radius: 10px;
  padding: 9px 11px; font: inherit; outline: none;
}
.cs-input textarea:focus { border-color: rgba(47, 111, 79, .5); }
.cs-input button {
  border: 0; border-radius: 10px; background: #2f6f4f; color: #fff;
  padding: 0 16px; cursor: pointer; font: inherit;
}
.cs-input button:disabled { opacity: .45; cursor: not-allowed; }
.cs-fade-enter-active, .cs-fade-leave-active { transition: all .18s ease; }
.cs-fade-enter-from, .cs-fade-leave-to { opacity: 0; transform: translateY(8px); }
</style>
