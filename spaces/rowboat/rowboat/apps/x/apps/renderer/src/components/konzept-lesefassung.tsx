import { createElement, useMemo, useState, type ReactNode } from 'react'
import { konzept } from '@x/shared'
import { lesefassung, type LeseKnoten, type LeseTag } from '@/lib/konzept-lesefassung'

/** Grundformat je Tag (nur Klassen, nie Attribute aus der Datei). */
const KLASSE: Partial<Record<LeseTag, string>> = {
  h1: 'mt-4 mb-2 text-xl font-semibold',
  h2: 'mt-4 mb-2 text-lg font-semibold',
  h3: 'mt-3 mb-1 text-base font-semibold',
  h4: 'mt-3 mb-1 text-sm font-semibold',
  h5: 'mt-2 mb-1 text-sm font-semibold',
  h6: 'mt-2 mb-1 text-sm font-semibold',
  p: 'my-2',
  div: 'my-1',
  ul: 'my-2 list-disc pl-6',
  ol: 'my-2 list-decimal pl-6',
  dt: 'font-semibold',
  dd: 'mb-1 pl-4',
  blockquote: 'my-3 border-l-4 border-border pl-3 italic',
  pre: 'my-2 overflow-x-auto whitespace-pre-wrap rounded bg-muted p-2 font-mono text-xs',
  code: 'font-mono text-[0.9em]',
  hr: 'my-4 border-border',
  table: 'my-2 border-collapse text-xs',
  th: 'border border-border px-2 py-1 text-left font-semibold',
  td: 'border border-border px-2 py-1 align-top',
}

function zeichne(knoten: LeseKnoten[]): ReactNode[] {
  return knoten.map((n, i) =>
    n.k === 'text' ? n.v : createElement(n.tag, { key: i, className: KLASSE[n.tag] }, n.kinder.length > 0 ? zeichne(n.kinder) : undefined),
  )
}

const BILDART: Record<string, string> = { slide: 'Folie', avatar_slide: 'Avatar + Folie', avatar_gross: 'Avatar groß', clip: 'Clip' }

function text(v: unknown): string {
  return typeof v === 'string' || typeof v === 'number' ? String(v) : ''
}

function Feld({ name, wert }: { name: string; wert: unknown }) {
  const t = text(wert)
  if (t === '') return null
  return (
    <p className="my-1">
      <span className="font-semibold">{name}:</span> {t}
    </p>
  )
}

/** Der Datenblock eines Videokonzepts als Text: die Seite zeichnet ihn sonst erst im (hier nicht laufenden) Skript. */
function VideoDaten({ video }: { video: konzept.VideoKonzept }) {
  const stufen = Array.isArray(video.stufen) ? video.stufen : []
  return (
    <div className="mt-4 border-t border-border pt-3">
      <h2 className="mb-2 text-lg font-semibold">Videokonzept</h2>
      <Feld name="Thema" wert={video.thema} />
      <Feld name="Zielgruppe" wert={video.zielgruppe} />
      <Feld name="Minuten" wert={video.minuten} />
      <Feld name="Hook" wert={video.hook} />
      <Feld name="Kernaussage" wert={video.kernaussage} />
      {stufen.map((stufe, i) => (
        <div key={i} className="my-3">
          <h3 className="mb-1 text-base font-semibold">{text(stufe?.name) || `Stufe ${i + 1}`}</h3>
          <ol className="list-decimal pl-6">
            {(Array.isArray(stufe?.szenen) ? stufe.szenen : []).map((szene, j) => (
              <li key={j} className="my-1">
                {text(szene?.kurz)}
                {BILDART[text(szene?.bildart)] && <span className="text-muted-foreground"> · {BILDART[text(szene?.bildart)]}</span>}
                {text(szene?.notiz) !== '' && <div className="text-xs text-muted-foreground">{text(szene?.notiz)}</div>}
              </li>
            ))}
          </ol>
        </div>
      ))}
      <Feld name="Abschluss" wert={video.abschluss} />
      <Feld name="Auftrag" wert={video.auftrag} />
    </div>
  )
}

/**
 * Lesefassung statt Seite, wenn kein Gastbereich eingerichtet ist: Text und Grundformat aus der Datei plus der
 * Datenblock als Text. Kein Rahmen, kein Gast, nichts aus der Datei läuft, Links sind nicht klickbar.
 */
/** Kurzer Satz unter dem Knopf, je Ergebnis von „In Rowboat öffnen". */
export const OEFFNEN_HINWEIS = {
  laeuft: 'Öffnet im Rowboat-Fenster …',
  eigenesFenster: 'Das hier ist schon das Rowboat-Fenster.',
  fehler: 'Das Rowboat-Fenster ist nicht erreichbar.',
} as const

export function KonzeptLesefassung({ html, path }: { html: string; path?: string }) {
  const [hinweis, setHinweis] = useState<string | null>(null)
  const oeffnen = () => {
    if (!path) return
    setHinweis(OEFFNEN_HINWEIS.laeuft)
    window.ipc
      .invoke('konzept:inRowboatOeffnen', { path })
      .then((r) => setHinweis(r.geoeffnet ? null : OEFFNEN_HINWEIS.eigenesFenster))
      .catch(() => setHinweis(OEFFNEN_HINWEIS.fehler))
  }
  const knoten = useMemo(() => lesefassung(html), [html])
  const daten = useMemo(() => konzept.readKonzept(html).daten, [html])
  const bezuege = (daten?.bezuege ?? []).filter((b): b is string => typeof b === 'string')
  return (
    <div className="absolute inset-0 overflow-auto bg-background" data-testid="konzept-lesefassung">
      <div className="sticky top-0 flex flex-wrap items-center gap-2 border-b border-border bg-muted px-3 py-1 text-xs text-muted-foreground">
        <span className="flex-1">Lesefassung: Skripte und Gestaltung des Konzepts sind hier aus, Links nur als Text.</span>
        {path && (
          <button
            type="button"
            onClick={oeffnen}
            className="rounded border border-border bg-background px-2 py-0.5 text-foreground hover:bg-accent"
          >
            In Rowboat öffnen
          </button>
        )}
        {hinweis && <span role="status">{hinweis}</span>}
      </div>
      <div className="mx-auto max-w-3xl px-4 py-3 text-sm leading-relaxed text-foreground">
        {zeichne(knoten)}
        {daten?.video && <VideoDaten video={daten.video} />}
        {bezuege.length > 0 && (
          <div className="mt-4 border-t border-border pt-3">
            <h2 className="mb-1 text-sm font-semibold">Bezüge</h2>
            <ul className="list-disc pl-6">
              {bezuege.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}
