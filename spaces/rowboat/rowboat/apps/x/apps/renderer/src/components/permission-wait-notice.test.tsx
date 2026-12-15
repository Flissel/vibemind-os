import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PermissionWaitNotice } from './permission-wait-notice'
import type { PermissionWait } from '@/lib/session-chat/permission-wait'

const SINCE = '2026-12-15T10:00:00Z'
const wait: PermissionWait = { since: SINCE, toolNames: ['file-grep', 'file-list'], targets: ['/data/config'] }

// A fake wall clock the notice reads; fake timers drive its minute tick.
let nowMs = Date.parse(SINCE)
const clock = () => nowMs

beforeEach(() => {
  vi.useFakeTimers()
  nowMs = Date.parse(SINCE)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

function advanceMinutes(minutes: number) {
  act(() => {
    nowMs += minutes * 60_000
    vi.advanceTimersByTime(minutes * 60_000)
  })
}

describe('PermissionWaitNotice', () => {
  it('stays hidden before the deadline and appears after it without a new event', () => {
    render(<PermissionWaitNotice wait={wait} now={clock} />)
    expect(screen.queryByRole('alert')).toBeNull()

    advanceMinutes(14)
    expect(screen.queryByRole('alert')).toBeNull()

    advanceMinutes(1)
    const notice = screen.getByRole('alert')
    expect(notice).toHaveTextContent('Rowboat wartet seit 15 Minuten auf deine Freigabe für file-grep, file-list (/data/config).')
    expect(notice).toHaveTextContent('Es wurde nichts erlaubt.')

    advanceMinutes(5)
    expect(screen.getByRole('alert')).toHaveTextContent('seit 20 Minuten')
  })

  it('shows nothing without an open permission wait and runs no timer', () => {
    render(<PermissionWaitNotice wait={null} now={clock} />)
    expect(vi.getTimerCount()).toBe(0)
    advanceMinutes(60)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('disappears once the wait ends (answered, stopped or finished)', () => {
    const { rerender } = render(<PermissionWaitNotice wait={wait} now={clock} />)
    advanceMinutes(16)
    expect(screen.getByRole('alert')).toBeTruthy()
    rerender(<PermissionWaitNotice wait={null} now={clock} />)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('restarts the count when the run waits anew', () => {
    const { rerender } = render(<PermissionWaitNotice wait={wait} now={clock} />)
    advanceMinutes(16)
    expect(screen.getByRole('alert')).toBeTruthy()
    rerender(<PermissionWaitNotice wait={{ ...wait, since: new Date(nowMs).toISOString() }} now={clock} />)
    expect(screen.queryByRole('alert')).toBeNull()
  })
})
