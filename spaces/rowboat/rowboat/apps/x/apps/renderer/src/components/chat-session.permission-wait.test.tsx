import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reduceTurn } from '@x/shared/src/turns.js'
import { ChatSessionPane } from './chat-session'
import { buildSessionChatState, emptyOverlay } from '@/lib/session-chat/turn-view'
import { TS, humanOnlyWaitCancelledLog, humanOnlyWaitLog } from '@/lib/session-chat/test-fixtures'
import type { ChatTabViewState } from '@/lib/chat-conversation'

// Feeds the composer module subscribes to at import time.
vi.hoisted(() => {
  Object.assign(window, { ipc: { on: () => () => undefined, invoke: async () => undefined } })
})
vi.mock('@/lib/session-title', () => ({ useSessionTitle: () => undefined }))
vi.mock('@/lib/tab-meta', () => ({ useReportTabMeta: () => undefined }))

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(Date.parse(TS))
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function tabStateOf(log: Parameters<typeof reduceTurn>[0]): ChatTabViewState {
  return { runId: 'sess-1', ...buildSessionChatState([reduceTurn(log)], emptyOverlay()) }
}

function renderPane(tabState: ChatTabViewState, processing: boolean) {
  return render(
    <ChatSessionPane
      tab={{ id: 'tab-1', runId: 'sess-1', chatId: 'chat-1' }}
      isActive
      tabState={tabState}
      viewportAnchor={undefined}
      onPickPrompt={() => undefined}
      isToolOpenForTab={() => undefined}
      setToolOpenForTab={() => undefined}
      onPermissionResponse={() => undefined}
      activeIsWorking={false}
      activeIsProcessing={processing}
      activeIsReasoning={false}
    />,
  )
}

describe('ChatSessionPane — a run waiting on permission cards', () => {
  it('says it waits for the permission, then adds the notice after 15 minutes; never answers', () => {
    renderPane(tabStateOf(humanOnlyWaitLog('turn-1', 'sess-1')), true)
    expect(screen.getByText('Wartet auf deine Freigabe')).toBeTruthy()
    expect(screen.queryByText('Working...')).toBeNull()
    expect(screen.getAllByRole('button', { name: 'Allow' })).toHaveLength(2)
    expect(screen.queryByRole('alert')).toBeNull()

    act(() => {
      vi.advanceTimersByTime(15 * 60_000)
    })
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Rowboat wartet seit 15 Minuten auf deine Freigabe für file-grep, file-list (/data/config). Es wurde nichts erlaubt.',
    )
    // The cards are still there to answer.
    expect(screen.getAllByRole('button', { name: 'Allow' })).toHaveLength(2)
  })

  it('shows neither notice nor waiting text once the run was stopped', () => {
    renderPane(tabStateOf(humanOnlyWaitCancelledLog('turn-1', 'sess-1')), false)
    act(() => {
      vi.advanceTimersByTime(60 * 60_000)
    })
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByText('Wartet auf deine Freigabe')).toBeNull()
  })
})
