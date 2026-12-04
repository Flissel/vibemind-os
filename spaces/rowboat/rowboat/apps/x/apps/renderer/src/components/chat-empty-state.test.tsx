// VibeMind addition: the empty chat greets from the window.vibemind hook,
// and exactly as before without it.
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { vibemindHakenZuruecksetzen } from '@/lib/vibemind-hook'
import { ChatEmptyState } from './chat-empty-state'

vi.mock('@/components/tool-connections-card', () => ({ ToolConnectionsCard: () => null }))

afterEach(() => {
  cleanup()
  delete (window as unknown as { vibemind?: unknown }).vibemind
  vibemindHakenZuruecksetzen()
})

describe('ChatEmptyState Begruessung', () => {
  it('ohne Haken die Original-Begruessung', () => {
    render(<ChatEmptyState onPickPrompt={() => {}} />)
    expect(screen.getByText('What are we working on?')).toBeInTheDocument()
  })

  it('mit Haken die Begruessung des Space', () => {
    ;(window as unknown as { vibemind?: unknown }).vibemind = { begruessung: 'Womit fangen wir an?' }
    vibemindHakenZuruecksetzen()
    render(<ChatEmptyState onPickPrompt={() => {}} />)
    expect(screen.getByText('Womit fangen wir an?')).toBeInTheDocument()
    expect(screen.queryByText('What are we working on?')).not.toBeInTheDocument()
  })
})
