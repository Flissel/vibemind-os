import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { TurnConversation } from './turn-conversation'
import type { ConversationItem } from '@/lib/chat-conversation'
import { reduceTurn } from '@x/shared/src/turns.js'
import { buildSessionChatState, emptyOverlay } from '@/lib/session-chat/turn-view'
import { humanOnlyWaitCancelledLog, humanOnlyWaitLog } from '@/lib/session-chat/test-fixtures'

// Streamdown / collapsibles want these in jsdom.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const streamingItem: ConversationItem = {
  id: 'turn-1:a0',
  role: 'assistant',
  content: 'Hello wor',
  streaming: true,
  timestamp: 1,
}

const durableItem: ConversationItem = {
  id: 'turn-1:a0',
  role: 'assistant',
  content: 'Hello world, all done.',
  timestamp: 1,
}

describe('TurnConversation — streaming → durable identity', () => {
  it('opens a copy menu on the rendered assistant message', () => {
    render(<TurnConversation items={[durableItem]} />)
    fireEvent.contextMenu(screen.getByText(durableItem.content), { button: 2 })
    expect(screen.getByRole('menuitem', { name: 'Copy message' })).toBeTruthy()
  })

  it('keeps the assistant message DOM node across the swap (no remount flash)', () => {
    const { rerender } = render(<TurnConversation items={[streamingItem]} />)
    const before = document.querySelector('[data-message-id="turn-1:a0"]')
    expect(before).not.toBeNull()

    rerender(<TurnConversation items={[durableItem]} />)
    const after = document.querySelector('[data-message-id="turn-1:a0"]')
    // The exact same mounted element — a remount here replays Streamdown's
    // async highlighting and mermaid/chart rendering as a visible flash.
    expect(after).toBe(before)
    expect(after?.textContent).toContain('Hello world, all done.')
  })

  it('never renders the message twice at completion, and leaves no stale synthetic', () => {
    const { rerender } = render(<TurnConversation items={[streamingItem]} />)
    rerender(<TurnConversation items={[durableItem]} />)
    expect(document.querySelectorAll('[data-message-id="turn-1:a0"]')).toHaveLength(1)
  })

  it('renders durable messages directly (no smoothed reveal lag)', () => {
    render(<TurnConversation items={[durableItem]} />)
    const node = document.querySelector('[data-message-id="turn-1:a0"]')
    expect(node?.textContent).toContain('Hello world, all done.')
  })
})

describe('TurnConversation — permission cards for a waiting run', () => {
  function waitingState() {
    return buildSessionChatState([reduceTurn(humanOnlyWaitLog('turn-1', 'sess-1'))], emptyOverlay())
  }

  it('renders an answerable card for each human-only request the run waits on', async () => {
    const state = waitingState()
    const onPermissionResponse = vi.fn()
    render(
      <TurnConversation
        items={state.conversation}
        permissionRequests={state.allPermissionRequests}
        permissionResponses={state.permissionResponses}
        autoPermissionDecisions={state.autoPermissionDecisions}
        onPermissionResponse={onPermissionResponse}
        // chat-session passes isActive && isProcessing && !isWaitingOnHuman.
        permissionIsProcessing={state.isProcessing && !state.isWaitingOnHuman}
      />,
    )
    const allow = screen.getAllByRole('button', { name: 'Allow' })
    const deny = screen.getAllByRole('button', { name: 'Deny' })
    expect(allow).toHaveLength(2)
    expect(deny).toHaveLength(2)
    expect(allow.every((button) => !(button as HTMLButtonElement).disabled)).toBe(true)
    fireEvent.click(allow[0])
    fireEvent.click(deny[1])
    // The card answers on a microtask.
    await waitFor(() => expect(onPermissionResponse).toHaveBeenCalledTimes(2))
    expect(onPermissionResponse).toHaveBeenCalledWith('grep-1', [], 'approve')
    expect(onPermissionResponse).toHaveBeenCalledWith('list-1', [], 'deny')
  })

  it('renders a card even when no tool row carries its id, once', () => {
    const state = waitingState()
    const items = state.conversation.filter((item) => item.id !== 'grep-1')
    render(
      <TurnConversation
        items={items}
        permissionRequests={state.allPermissionRequests}
        onPermissionResponse={vi.fn()}
      />,
    )
    expect(screen.getAllByRole('button', { name: 'Allow' })).toHaveLength(2)
  })

  it('shows no card once the waiting run was stopped', () => {
    const state = buildSessionChatState(
      [reduceTurn(humanOnlyWaitCancelledLog('turn-1', 'sess-1'))],
      emptyOverlay(),
    )
    render(
      <TurnConversation
        items={state.conversation}
        permissionRequests={state.allPermissionRequests}
        onPermissionResponse={vi.fn()}
      />,
    )
    expect(screen.queryAllByRole('button', { name: 'Allow' })).toHaveLength(0)
  })
})
