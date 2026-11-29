import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  BEZUG_FARBE,
  GRAPH_ANSICHT_SCHLUESSEL,
  konzeptGraphAnsicht,
  konzeptNotizKnoten,
  leseGraphAnsicht,
  merkeGraphAnsicht,
} from './konzept-graph-ansicht'

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('konzept-graph-ansicht', () => {
  it('merkt die Wahl unter rowboat.graph.ansicht, Vorgabe notizen', () => {
    expect(leseGraphAnsicht()).toBe('notizen')
    merkeGraphAnsicht('konzepte')
    expect(localStorage.getItem(GRAPH_ANSICHT_SCHLUESSEL)).toBe('konzepte')
    expect(leseGraphAnsicht()).toBe('konzepte')
    localStorage.setItem(GRAPH_ANSICHT_SCHLUESSEL, 'quatsch')
    expect(leseGraphAnsicht()).toBe('notizen')
  })

  it('gesperrter Speicher wirft nicht', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('gesperrt') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('gesperrt') })
    expect(leseGraphAnsicht()).toBe('notizen')
    expect(() => merkeGraphAnsicht('konzepte')).not.toThrow()
  })

  it('setzt den Konzepte-Graphen in die Form der 2D-Ansicht um', () => {
    const g = konzeptGraphAnsicht({
      nodes: [
        { id: 'knowledge/Konzepte/a.html', label: 'A', art: 'konzept' },
        { id: 'knowledge/Konzepte/v.html', label: 'V', art: 'videokonzept' },
        { id: 'knowledge/Konzepte/h.html', label: 'H', art: 'html' },
        { id: 'knowledge/Marke.md', label: 'Marke', art: 'notiz' },
      ],
      edges: [
        { source: 'knowledge/Konzepte/a.html', target: 'knowledge/Marke.md', kind: 'verweis' },
        { source: 'knowledge/Konzepte/v.html', target: 'knowledge/Marke.md', kind: 'verweis' },
      ],
    })
    expect(g.nodes.map((n) => n.group)).toEqual(['Konzept', 'Videokonzept', 'HTML-Seite', 'Notiz (Bezug)'])
    expect(g.nodes.every((n) => n.level === undefined)).toBe(true)
    const notiz = g.nodes[3]
    expect(notiz.color).toBe(BEZUG_FARBE.color)
    expect(notiz.degree).toBe(2)
    // Nebenknoten sind kleiner als jeder Hauptknoten, auch bei vielen Kanten (Hauptknoten ohne Kante: 6)
    const viele = konzeptGraphAnsicht({
      nodes: [
        { id: 'k', label: 'K', art: 'konzept' },
        { id: 'n', label: 'N', art: 'notiz' },
        ...Array.from({ length: 30 }, (_, i) => ({ id: `c${i}`, label: `C${i}`, art: 'konzept' as const })),
      ],
      edges: Array.from({ length: 30 }, (_, i) => ({ source: `c${i}`, target: 'n', kind: 'verweis' as const })),
    })
    const n = viele.nodes.find((x) => x.id === 'n')!
    const k = viele.nodes.find((x) => x.id === 'k')!
    expect(n.degree).toBe(30)
    expect(k.degree).toBe(0)
    expect(n.radius).toBeLessThan(k.radius)
    expect(notiz.radius).toBeLessThan(g.nodes[0].radius)
    expect(g.edges).toEqual([
      { source: 'knowledge/Konzepte/a.html', target: 'knowledge/Marke.md' },
      { source: 'knowledge/Konzepte/v.html', target: 'knowledge/Marke.md' },
    ])
  })

  it('Konzept im Notizen-Graphen: normal groß, Farbe und Legende der Art, Ebene nur mit Einordnung', () => {
    const v = konzeptNotizKnoten('knowledge/Konzepte/v.html', 'V', 2, 'videokonzept', { level: 3, parentId: 'knowledge/Marke.md' })
    expect(v.group).toBe('Videokonzept')
    expect(v.color).not.toBe(BEZUG_FARBE.color)
    expect(v.radius).toBe(10) // wie eine Notiz: 6 + min(18, 2 * Grad)
    expect(v.level).toBe(3)
    expect(v.parentId).toBe('knowledge/Marke.md')
    expect(v.hervorgehoben).toBe(true) // 3D: Leuchtrand und Mindestgröße
    const k = konzeptNotizKnoten('knowledge/Konzepte/a.html', 'A', 0, 'konzept')
    expect(k.group).toBe('Konzept')
    expect(k.color).not.toBe(v.color)
    expect(k.level).toBeUndefined()
    expect('parentId' in k).toBe(false)
  })
})
