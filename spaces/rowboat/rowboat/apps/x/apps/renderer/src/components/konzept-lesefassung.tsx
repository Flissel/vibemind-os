import { createElement, useEffect, useMemo, useState, type ReactNode } from 'react'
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
/** Kurzer Satz neben dem Umschalter, je Ergebnis von „Gezeichnet". */
export const ZEICHNEN_HINWEIS = {
  laeuft: 'Wird gezeichnet …',
  eigenesFenster: 'Gezeichnet gibt es nur in VibeMind.',
  fehler: 'Konnte nicht gezeichnet werden, hier die Lesefassung.',
} as const

export function KonzeptLesefassung({
  html,
  path,
  active = true,
}: {
  html: string
  path?: string
  /** Vorn sichtbar? Bereitgehaltene Ansichten (Zwischenspeicher) bleiben eingehängt, sind aber nicht vorn. */
  active?: boolean
}) {
  const [hinweis, setHinweis] = useState<string | null>(null)
  // Nur der Pfad geht hinaus; die voice-App liest die Datei selbst und zeigt sie abgeschottet über dieser Fläche.
  const zeichnen = (vonHand: boolean) => {
    if (!path || !window.ipc) return
    if (vonHand) setHinweis(ZEICHNEN_HINWEIS.laeuft)
    window.ipc
      .invoke('konzept:gezeichnetZeigen', { path })
      .then((r) => setHinweis(r.gezeigt || !vonHand ? null : ZEICHNEN_HINWEIS.eigenesFenster))
      .catch(() => setHinweis(ZEICHNEN_HINWEIS.fehler))
  }
  // Konzept vorn: gleich gezeichnet zeigen — beim Öffnen und jedes Mal, wenn ein bereitgehaltenes
  // Konzept wieder nach vorn kommt (sonst bliebe das zuletzt gezeichnete stehen). Im Hintergrund nie;
  // zurück zur Lesefassung bleibt hier.
  useEffect(() => {
    if (!active) return
    setHinweis(null)
    zeichnen(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, active])
  const knoten = useMemo(() => lesefassung(html), [html])
  const daten = useMemo(() => konzept.readKonzept(html).daten, [html])
  const bezuege = (daten?.bezuege ?? []).filter((b): b is string => typeof b === 'string')
  return (
    <div className="absolute inset-0 overflow-auto bg-background" data-testid="konzept-lesefassung">
      <div className="sticky top-0 flex flex-wrap items-center gap-2 border-b border-border bg-muted px-3 py-1 text-xs text-muted-foreground">
        <span>Lesefassung: Skripte und Gestaltung des Konzepts sind hier aus, Links nur als Text.</span>
        {path && (
          <span className="inline-flex shrink-0 overflow-hidden rounded-md border border-border" role="group" aria-label="Ansicht">
            <button
              type="button"
              onClick={() => zeichnen(true)}
              aria-pressed={false}
              data-testid="konzept-gezeichnet"
              className="bg-primary px-3 py-1 text-xs font-semibold text-primary-foreground hover:bg-primary/90"
            >
              Gezeichnet
            </button>
            <button type="button" aria-pressed={true} disabled className="bg-background px-3 py-1 text-xs font-semibold text-foreground">
              Lesefassung
            </button>
          </span>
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
