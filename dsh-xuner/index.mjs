// Xuner for DeepSeek Harness. Only observe live lifecycle notifications.
import { createHash, randomUUID } from 'node:crypto'
import { mkdirSync, writeFileSync, renameSync, unlinkSync } from 'node:fs'
import { join, isAbsolute } from 'node:path'

export const name = 'xuner-status'

export function apply(ctx, config = {}) {
  const directory = config.eventsDir
  if (typeof directory !== 'string' || !isAbsolute(directory)) return
  const live = new Map()
  const clock = () => Date.now() / 1000

  function send(item, state, at = clock()) {
    let tmp
    try {
      mkdirSync(directory, { recursive: true })
      const file = join(directory, 'dsh-' + item.key + '.json')
      tmp = file + '.' + randomUUID() + '.tmp'
      const record = { state, started: item.started, at, last_active: at }
      writeFileSync(tmp, JSON.stringify(record), { flag: 'wx', mode: 0o600 })
      renameSync(tmp, file)
      item.last = at
      item.state = state
    } catch {
      // A locked display file must never prevent an agent turn.
      if (tmp) { try { unlinkSync(tmp) } catch {} }
    }
  }

  function start(id) {
    if (id == null || live.has(id)) return
    const key = createHash('sha256').update(String(id)).digest('hex').slice(0, 24)
    const item = { key, started: clock(), last: 0, tools: 0, approvals: 0 }
    live.set(id, item)
    send(item, 'thinking')
  }

  function finish(id, state) {
    const item = live.get(id)
    if (!item) return
    live.delete(id)
    send(item, state)
  }

  ctx.on('agent/status', ({ agent, status }) => {
    const id = agent?.session?.id ?? agent?.id
    if (status === 'running') start(id)
    if (status === 'idle') finish(id, 'done')
  })
  ctx.on('agent/error', ({ agent }) => finish(agent?.session?.id ?? agent?.id, 'error'))
  ctx.on('agent/disposed', ({ agent }) => finish(agent?.session?.id ?? agent?.id, 'idle'))
  ctx.on('session/event', (session, event) => {
    const id = session?.id
    if (event.type === 'turn/start') start(id)
    const item = live.get(id)
    if (!item) return
    switch (event.type) {
      case 'turn/end': {
        const reason = event.data?.reason
        const kind = reason?.kind ?? reason
        if (['aborted', 'interrupted', 'cancelled', 'canceled', 'forked'].includes(kind))
          return finish(id, 'idle')
        if (['error', 'blocked', 'max-tokens', 'failed'].includes(kind))
          return finish(id, 'error')
        return finish(id, 'done')
      }
      case 'step/start': item.tools = 0; break
      case 'tool/call': item.tools++; break
      case 'tool/start': item.tools = Math.max(item.tools, 1); break
      case 'tool/result': item.tools = Math.max(0, item.tools - 1); break
      case 'approval/asked': item.approvals++; break
      case 'approval/decided': item.approvals = Math.max(0, item.approvals - 1); break
      default: return
    }
    const state = item.approvals ? 'waiting' : item.tools ? 'working' : 'thinking'
    if (state !== item.state) send(item, state)
  })

  ctx.effect(() => {
    const timer = setInterval(() => {
      for (const item of live.values()) {
        if (clock() - item.last >= 25) send(item, item.state || 'thinking')
      }
    }, 30000)
    timer.unref?.()
    return () => {
      clearInterval(timer)
      for (const id of live.keys()) finish(id, 'idle')
    }
  })
}
