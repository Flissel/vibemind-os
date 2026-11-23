import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { VibemindSpacesPage } from './vibemind-spaces-page'

const DATEIEN: Record<string, string> = {
  'vibemind-spaces/ideas.md': '---\nspace: ideas\nagent: brain-ideas\ntitel: Ideen\nrolle: Pflegt die Ideen.\nstand: läuft\nbeispiele:\n- mach das rückgängig\n- zeig mir alle Ideen\n---\n',
  'vibemind-spaces/n8n.md': '---\nspace: n8n\nagent: brain-n8n\ntitel: n8n\nrolle: Legt Abläufe an.\nstand: noch nicht angeschlossen\ngeplant: Abläufe aus einer Beschreibung.\n---\n',
}
const invoke = vi.fn()
const writeText = vi.fn(async () => undefined)

beforeEach(() => {
  Object.assign(window, { ipc: { invoke } })
  Object.assign(navigator, { clipboard: { writeText } })
  invoke.mockImplementation(async (ch: string, args: { path: string }) => {
    if (ch === 'workspace:exists') return { exists: true }
    if (ch === 'workspace:readdir') return Object.keys(DATEIEN).map((p) => ({ name: p.split('/')[1], path: p, kind: 'file' }))
    if (ch === 'workspace:readFile') return { data: DATEIEN[args.path] }
    throw new Error(`unerwartet ${ch}`)
  })
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('VibemindSpacesPage', () => {
  it('zeigt Titel, Rolle, Stand, Beispiele und Geplantes, ohne Knopf zum Ausfuehren', async () => {
    render(<VibemindSpacesPage visible />)
    const ideen = await screen.findByRole('region', { name: 'Ideen' })
    expect(ideen).toHaveTextContent('Pflegt die Ideen.')
    expect(ideen).toHaveTextContent('läuft')
    const n8n = screen.getByRole('region', { name: 'n8n' })
    expect(n8n).toHaveTextContent('noch nicht angeschlossen')
    expect(n8n).toHaveTextContent('Geplant: Abläufe aus einer Beschreibung.')
    // Die einzigen Knoepfe sind die Beispielsaetze (kopieren); nichts startet, schaltet ein oder fuehrt aus.
    const knoepfe = screen.getAllByRole('button')
    expect(knoepfe.map((k) => k.textContent)).toEqual(['„mach das rückgängig“', '„zeig mir alle Ideen“'])
    expect(screen.queryByText(/starten|ausführen|einschalten|aktivieren/i)).toBeNull()
  })

  it('Klick auf einen Beispielsatz kopiert ihn nur und ruft keinen weiteren Kanal', async () => {
    render(<VibemindSpacesPage visible />)
    fireEvent.click(await screen.findByRole('button', { name: '„mach das rückgängig“' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('mach das rückgängig'))
    expect(new Set(invoke.mock.calls.map((c) => c[0]))).toEqual(new Set(['workspace:exists', 'workspace:readdir', 'workspace:readFile']))
  })

  it('meldet einen fehlenden Ordner und liest unsichtbar nichts', async () => {
    invoke.mockImplementation(async () => ({ exists: false }))
    const { rerender } = render(<VibemindSpacesPage visible={false} />)
    expect(invoke).not.toHaveBeenCalled()
    rerender(<VibemindSpacesPage visible />)
    expect(await screen.findByText(/Noch keine VibeMind-Spaces ausgeliefert/)).toBeInTheDocument()
  })
})
