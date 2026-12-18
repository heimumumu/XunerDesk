import { test } from 'node:test'
import { strict as assert } from 'node:assert'
import { mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { apply } from './dsh-xuner/index.mjs'

test('DSH notifications retain only status, preserve concurrency, and respect terminal states', () => {
  const eventsDir = mkdtempSync(join(tmpdir(), 'xuner-test-'))
  const listeners = new Map()
  let cleanup
  const ctx = { on: (k, cb) => listeners.set(k, cb), effect: fn => { cleanup = fn() } }
  const a = { id: 'private-session-one' }
  const b = { id: 'private-session-two' }
  const status = (session, status) => listeners.get('agent/status')({agent: {session}, status})
  const send = (session, type, data = {}) => listeners.get('session/event')(session, {type, data})
  const rows = () => readdirSync(eventsDir).map(file => {
    assert.match(file, /^dsh-[0-9a-f]{24}\.json$/)
    const row = JSON.parse(readFileSync(join(eventsDir, file), 'utf8'))
    assert.deepEqual(Object.keys(row).sort(), ['at','last_active','started','state'])
    return row.state
  }).sort()
  try {
    apply(ctx, {eventsDir})
    send(a, 'message/end', {text: 'private'})
    assert.deepEqual(rows(), [])
    status(a, 'running')
    send(a, 'turn/start')
    assert.deepEqual(rows(), ['thinking'])
    send(a, 'tool/call')
    send(a, 'tool/start')
    assert.deepEqual(rows(), ['working'])
    send(a, 'approval/asked')
    assert.deepEqual(rows(), ['waiting'])
    send(a, 'approval/decided')
    assert.deepEqual(rows(), ['working'])
    send(a, 'tool/result')
    assert.deepEqual(rows(), ['thinking'])
    send(b, 'turn/start')
    send(a, 'turn/end', {reason:{kind:'completed'}})
    status(a, 'idle')
    assert.deepEqual(rows(), ['done', 'thinking'])
    listeners.get('agent/error')({agent:{session:b}, error: 'private'})
    status(b, 'idle')
    assert.deepEqual(rows(), ['done', 'error'])
    status(a, 'running')
    send(a, 'turn/end', {reason:{kind:'aborted'}})
    assert.deepEqual(rows(), ['error', 'idle'])
    status(b, 'running')
    cleanup()
    assert.deepEqual(rows(), ['idle', 'idle'])
  } finally {
    cleanup?.()
    rmSync(eventsDir, {recursive:true, force:true})
  }
})
