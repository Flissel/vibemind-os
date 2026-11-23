import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { kartenLaden, lesekarte, sortiert } from './karte'

const LAEUFT = `---
space: ideas
agent: brain-ideas
titel: Ideen
rolle: 'Pflegt die Ideen: anlegen und ändern.'
stand: läuft
beispiele:
- mach das rückgängig
- nimm die letzte Änderung zurück
---
<!-- erzeugt -->
`
const GEPLANT = `---\r\nspace: n8n\r\nagent: brain-n8n\r\ntitel: n8n\r\nrolle: Legt Abläufe an.\r\nstand: noch nicht angeschlossen\r\ngeplant: Abläufe aus einer Beschreibung.\r\nbeispiele:\r\n- darf nicht erscheinen\r\n---\r\n`

describe('lesekarte', () => {
  it('liest eine laufende Karte mit Beispielen', () => {
    expect(lesekarte(LAEUFT)).toEqual({
      space: 'ideas', agent: 'brain-ideas', titel: 'Ideen', rolle: 'Pflegt die Ideen: anlegen und ändern.',
      laeuft: true, beispiele: ['mach das rückgängig', 'nimm die letzte Änderung zurück'], geplant: null,
    })
  })
  it('zeigt bei nicht angeschlossenen keine Beispiele, aber das Geplante (auch mit CRLF)', () => {
    expect(lesekarte(GEPLANT)).toMatchObject({ laeuft: false, beispiele: [], geplant: 'Abläufe aus einer Beschreibung.' })
  })
  it('verwirft Dateien ohne Kopf, mit kaputtem YAML oder ohne Pflichtfeld', () => {
    expect(lesekarte('nur Text')).toBeNull()
    expect(lesekarte('---\nspace: [\n---\n')).toBeNull()
    expect(lesekarte(LAEUFT.replace('agent: brain-ideas\n', ''))).toBeNull()
    // Ein Rowboat-Agent (name + Text als instructions) ist keine Karte.
    expect(lesekarte('---\nname: x\ndescription: y\n---\nDu bist ein Agent.')).toBeNull()
  })
  it('sortiert laufende zuerst, dann nach Titel', () => {
    const a = lesekarte(LAEUFT)!, b = lesekarte(GEPLANT)!
    expect(sortiert([b, a]).map((k) => k.space)).toEqual(['ideas', 'n8n'])
  })
})

describe('kartenLaden', () => {
  it('liest nur ueber die Lese-Kanaele, ohne README, und meldet einen fehlenden Ordner', async () => {
    const invoke = vi.fn(async (ch: string, args: { path: string }) => {
      if (ch === 'workspace:exists') return { exists: true }
      if (ch === 'workspace:readdir') return [
        { name: 'ideas.md', path: 'vibemind-spaces/ideas.md', kind: 'file' },
        { name: 'README.md', path: 'vibemind-spaces/README.md', kind: 'file' },
        { name: 'kaputt.md', path: 'vibemind-spaces/kaputt.md', kind: 'file' },
      ]
      if (ch === 'workspace:readFile') return { data: args.path.endsWith('ideas.md') ? LAEUFT : 'kein Kopf' }
      throw new Error(`unerwartet ${ch}`)
    })
    const karten = await kartenLaden(invoke as unknown as typeof window.ipc.invoke)
    expect(karten).toHaveLength(1)
    expect(new Set(invoke.mock.calls.map((c) => c[0]))).toEqual(new Set(['workspace:exists', 'workspace:readdir', 'workspace:readFile']))
    expect(invoke.mock.calls.some((c) => String(c[1]?.path).endsWith('README.md'))).toBe(false)

    invoke.mockImplementation(async () => ({ exists: false }) as never)
    expect(await kartenLaden(invoke as unknown as typeof window.ipc.invoke)).toBe('kein_ordner')
  })
})

// Die Karten, die der Erzeuger im aeusseren Repo schreibt (spaces/rowboat/vibemind-spaces), muessen alle lesbar sein.
const ERZEUGT = join(__dirname, '..', '..', '..', '..', '..', '..', '..', '..', 'vibemind-spaces')
describe.skipIf(!existsSync(ERZEUGT))('erzeugte Karten', () => {
  it('sind alle lesbar und tragen kein Feld des Agenten-Schemas', () => {
    const dateien = readdirSync(ERZEUGT).filter((n) => n.endsWith('.md') && n !== 'README.md')
    expect(dateien.length).toBeGreaterThan(0)
    for (const n of dateien) {
      const inhalt = readFileSync(join(ERZEUGT, n), 'utf8')
      expect(lesekarte(inhalt), n).not.toBeNull()
      expect(inhalt).not.toMatch(/^(name|instructions|tools|provider|model):/m)
    }
  })
})
