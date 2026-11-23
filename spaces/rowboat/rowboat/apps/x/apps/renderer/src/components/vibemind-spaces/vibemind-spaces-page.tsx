// VibeMind: Ansicht "VibeMind-Spaces". Liest WorkDir/vibemind-spaces/*.md nur; kein Knopf zum Ausfuehren
// oder Einschalten. Ein Klick auf einen Beispielsatz kopiert ihn hoechstens in die Zwischenablage.
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { kartenLaden, type SpaceKarte } from './karte'

type Zustand = { art: 'laden' } | { art: 'kein_ordner' } | { art: 'fehler' } | { art: 'fertig'; karten: SpaceKarte[] }

export function VibemindSpacesPage({ visible }: { visible: boolean }) {
  const [zustand, setZustand] = useState<Zustand>({ art: 'laden' })

  useEffect(() => {
    if (!visible) return
    let aus = false
    kartenLaden(window.ipc.invoke)
      .then((r) => { if (!aus) setZustand(r === 'kein_ordner' ? { art: 'kein_ordner' } : { art: 'fertig', karten: r }) })
      .catch(() => { if (!aus) setZustand({ art: 'fehler' }) })
    return () => { aus = true }
  }, [visible])

  const kopieren = (satz: string) => {
    navigator.clipboard.writeText(satz)
      .then(() => toast.success('Satz kopiert – im VibeMind-Chat einfügen'))
      .catch(() => toast.error('Kopieren fehlgeschlagen'))
  }

  return (
    <div className="h-full overflow-auto">
      <div className="mx-auto max-w-4xl px-8 py-10 flex flex-col gap-6">
        <div>
          <h1 className="text-2xl font-semibold">VibeMind-Spaces</h1>
          <p className="text-sm text-muted-foreground">
            Was die Spaces von VibeMind können. Ausgeführt wird über OpenFang durch das Gehirn; Aufträge stellst du im VibeMind-Chat.
          </p>
        </div>

        {zustand.art === 'laden' && <p className="text-sm text-muted-foreground">Lade …</p>}
        {zustand.art === 'kein_ordner' && (
          <p className="text-sm text-muted-foreground">Noch keine VibeMind-Spaces ausgeliefert (Ordner „vibemind-spaces“ fehlt).</p>
        )}
        {zustand.art === 'fehler' && (
          <div role="alert" className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-sm">VibeMind-Spaces konnten nicht gelesen werden.</div>
        )}
        {zustand.art === 'fertig' && zustand.karten.length === 0 && (
          <p className="text-sm text-muted-foreground">Keine lesbaren Einträge.</p>
        )}

        {zustand.art === 'fertig' && zustand.karten.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2">
            {zustand.karten.map((k) => (
              <section key={k.space} aria-label={k.titel} className="rounded-lg border border-border bg-card p-4 flex flex-col gap-3">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{k.titel}</span>
                  <span className={`ml-auto inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs ${
                    k.laeuft ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400' : 'bg-zinc-500/15 text-muted-foreground'}`}>
                    <span className={`inline-block h-1.5 w-1.5 rounded-full ${k.laeuft ? 'bg-emerald-500' : 'bg-zinc-400'}`} aria-hidden />
                    {k.laeuft ? 'läuft' : 'noch nicht angeschlossen'}
                  </span>
                </div>
                <p className="text-sm">{k.rolle}</p>
                {k.beispiele.length > 0 && (
                  <div className="flex flex-col gap-1.5">
                    <span className="text-xs text-muted-foreground">Das kannst du sagen (Klick kopiert):</span>
                    <ul className="flex flex-col gap-1">
                      {k.beispiele.map((s) => (
                        <li key={s}>
                          <button type="button" title="In die Zwischenablage kopieren" onClick={() => kopieren(s)}
                            className="w-full text-left rounded-md border border-border px-2.5 py-1 text-sm hover:bg-accent">„{s}“</button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {k.geplant && <p className="text-xs text-muted-foreground">Geplant: {k.geplant}</p>}
                <p className="text-xs text-muted-foreground">Agent {k.agent} · über OpenFang durch das Gehirn</p>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
