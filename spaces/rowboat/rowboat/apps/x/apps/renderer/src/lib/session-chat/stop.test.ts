import { describe, expect, it, vi } from 'vitest'
import type { QueuedSessionMessage } from '@x/shared/src/sessions.js'
import { stopLatestTurn } from './stop'

const queued: QueuedSessionMessage = {
  queueId: 'q1',
  message: { role: 'user', content: 'later' },
  ts: '2026-07-02T10:00:00Z',
}

describe('stopLatestTurn', () => {
  it('stops the latest turn and hands back the drained queue', async () => {
    const stop = vi.fn(async () => [queued])
    const result = await stopLatestTurn({ currentTurnId: () => 'turn-1', stop })
    expect(stop).toHaveBeenCalledTimes(1)
    expect(result).toEqual({ kind: 'stopped', dequeued: [queued] })
  })

  it('reports that nothing runs when the session has no turn (no call made)', async () => {
    const stop = vi.fn(async () => [])
    const result = await stopLatestTurn({ currentTurnId: () => null, stop })
    expect(stop).not.toHaveBeenCalled()
    expect(result).toEqual({ kind: 'nothing-to-stop' })
  })

  it('turns a failed stop into a visible failure instead of swallowing it', async () => {
    const stop = vi.fn(async () => {
      throw new Error('rpc sessions:stopTurn failed with status 502')
    })
    const result = await stopLatestTurn({ currentTurnId: () => 'turn-1', stop })
    expect(result).toEqual({ kind: 'failed', message: 'rpc sessions:stopTurn failed with status 502' })
  })
})
