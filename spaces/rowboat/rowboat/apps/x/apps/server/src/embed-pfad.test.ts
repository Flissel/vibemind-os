import path from 'node:path'
import { mkdtempSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { realpath } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { afterEach, describe, expect, it } from 'vitest'
import { EMBED_FORBIDDEN_PATH, embedPfadPruefen, type EmbedPfadDeps } from './embed-pfad.js'

// Gedachte Ordner: /ws ist der Arbeitsordner, /fremd liegt daneben. realpath bildet Verknuepfungen nach.
const ROOT = path.resolve('/ws')
function deps(echt: Record<string, string>, log: string[] = []): EmbedPfadDeps {
  return {
    root: () => ROOT,
    resolve: (rel) => {
      if (rel.includes('..')) throw new Error('Path outside workspace boundary')
      return path.join(ROOT, rel)
    },
    realpath: async (p) => {
      if (p in echt) return echt[p]
      const err = new Error('ENOENT') as Error & { code: string }
      err.code = 'ENOENT'
      throw err
    },
    log: (m) => log.push(m),
  }
}
const W = (rel: string) => path.join(ROOT, rel)
const FREMD = path.resolve('/fremd/k.html')

describe('embedPfadPruefen', () => {
  it('Datei im Arbeitsordner: laeuft durch', async () => {
    const d = deps({ [ROOT]: ROOT, [W('knowledge/Konzepte/a.html')]: W('knowledge/Konzepte/a.html') })
    await expect(embedPfadPruefen('workspace:readFile', { path: 'knowledge/Konzepte/a.html' }, d)).resolves.toBeUndefined()
    await expect(embedPfadPruefen('workspace:stat', { path: 'knowledge/Konzepte/a.html' }, d)).resolves.toBeUndefined()
  })

  it('Ordner-Verknuepfung im Pfad nach draussen: forbidden_path, Grund im Protokoll', async () => {
    const log: string[] = []
    const d = deps({ [ROOT]: ROOT, [W('knowledge/x/k.html')]: FREMD }, log)
    for (const kanal of ['workspace:stat', 'workspace:readFile']) {
      await expect(embedPfadPruefen(kanal, { path: 'knowledge/x/k.html' }, d)).rejects.toMatchObject({
        code: EMBED_FORBIDDEN_PATH,
        message: expect.stringContaining(EMBED_FORBIDDEN_PATH),
      })
    }
    expect(log).toHaveLength(2)
    expect(log[0]).toContain('Verknuepfung')
  })

  it('Verknuepfung, die im Arbeitsordner bleibt: laeuft durch', async () => {
    const d = deps({ [ROOT]: ROOT, [W('knowledge/alias/a.html')]: W('knowledge/Konzepte/a.html') })
    await expect(embedPfadPruefen('workspace:readFile', { path: 'knowledge/alias/a.html' }, d)).resolves.toBeUndefined()
  })

  it('Nachbarordner mit gleichem Anfang zaehlt nicht als drinnen', async () => {
    const d = deps({ [ROOT]: ROOT, [W('k.html')]: path.resolve('/ws-anders/k.html') })
    await expect(embedPfadPruefen('workspace:readFile', { path: 'k.html' }, d)).rejects.toMatchObject({ code: EMBED_FORBIDDEN_PATH })
  })

  it('Arbeitsordner selbst verknuepft: echter Ordner gilt als Wurzel', async () => {
    const echt = path.resolve('/daten/ws')
    const d = deps({ [ROOT]: echt, [W('knowledge/a.md')]: path.join(echt, 'knowledge/a.md') })
    await expect(embedPfadPruefen('workspace:stat', { path: 'knowledge/a.md' }, d)).resolves.toBeUndefined()
  })

  it('fehlendes Ziel: der Kanal entscheidet selbst', async () => {
    const d = deps({ [ROOT]: ROOT })
    await expect(embedPfadPruefen('workspace:readFile', { path: 'knowledge/fehlt.html' }, d)).resolves.toBeUndefined()
  })

  it('andere Kanaele und Aufrufe ohne Pfad laufen ungeprueft durch', async () => {
    const d = deps({ [ROOT]: ROOT, [W('knowledge/x/k.html')]: FREMD })
    await expect(embedPfadPruefen('workspace:readdir', { path: 'knowledge/x/k.html' }, d)).resolves.toBeUndefined()
    await expect(embedPfadPruefen('workspace:readFile', {}, d)).resolves.toBeUndefined()
    await expect(embedPfadPruefen('workspace:readFile', null, d)).resolves.toBeUndefined()
  })

  it('.. wird schon beim Aufloesen abgelehnt', async () => {
    const d = deps({ [ROOT]: ROOT })
    await expect(embedPfadPruefen('workspace:readFile', { path: '../fremd/k.html' }, d)).rejects.toThrow(/outside workspace/)
  })
})

describe('embedPfadPruefen mit echtem Dateisystem', () => {
  let tmp = ''
  afterEach(() => {
    if (tmp) rmSync(tmp, { recursive: true, force: true })
    tmp = ''
  })

  it('Junction/Symlink auf einen Ordner ausserhalb wird erkannt', async () => {
    tmp = mkdtempSync(path.join(tmpdir(), 'embed-pfad-'))
    const ws = path.join(tmp, 'ws')
    const fremd = path.join(tmp, 'fremd')
    mkdirSync(path.join(ws, 'knowledge', 'Konzepte'), { recursive: true })
    mkdirSync(fremd)
    writeFileSync(path.join(ws, 'knowledge', 'Konzepte', 'a.html'), '<p>a</p>')
    writeFileSync(path.join(fremd, 'k.html'), '<p>k</p>')
    // Auf Windows ohne Sonderrechte geht 'junction' fuer Ordner; anderswo ein normaler Symlink.
    symlinkSync(fremd, path.join(ws, 'knowledge', 'x'), process.platform === 'win32' ? 'junction' : 'dir')
    const d: EmbedPfadDeps = { root: () => ws, resolve: (rel) => path.join(ws, rel), realpath: (p) => realpath(p) }
    await expect(embedPfadPruefen('workspace:readFile', { path: 'knowledge/Konzepte/a.html' }, d)).resolves.toBeUndefined()
    await expect(embedPfadPruefen('workspace:readFile', { path: 'knowledge/x/k.html' }, d)).rejects.toMatchObject({ code: EMBED_FORBIDDEN_PATH })
  })
})
