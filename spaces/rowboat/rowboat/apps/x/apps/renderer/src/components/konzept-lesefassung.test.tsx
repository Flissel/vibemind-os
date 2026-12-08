import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { lesefassung, linkText, type LeseKnoten } from '@/lib/konzept-lesefassung'
import { KonzeptLesefassung, ZEICHNEN_HINWEIS } from './konzept-lesefassung'

declare global {
  interface Window {
    __lesefassungLauf?: number
  }
}

afterEach(() => {
  cleanup()
  delete window.__lesefassungLauf
})

/** Jede Nutzlast setzt diesen Zähler, falls sie je ausgeführt wird. */
const LAUF = 'window.__lesefassungLauf=(window.__lesefassungLauf||0)+1'

const FEINDLICH = `<!doctype html><html><head>
<title>T</title>
<base href="https://fremd.example/">
<meta http-equiv="refresh" content="0;url=https://fremd.example/weg">
<link rel="stylesheet" href="https://fremd.example/a.css">
<script>${LAUF}</script>
</head>
<body onload="${LAUF}">
<h1 onclick="${LAUF}" style="color:red" class="x">Überschrift</h1>
<p onmouseover="${LAUF}">Absatz mit <b>fett</b> und <i>kursiv</i>.</p>
<img src="https://fremd.example/bild.png" onerror="${LAUF}" alt="Ein Bild">
<img src="x" onerror="${LAUF}">
<a href="javascript:${LAUF}">Böser Link</a>
<a href=" JaVaScRiPt:${LAUF}">Noch einer</a>
<a href="https://a.example/x" onclick="${LAUF}">Guter Link</a>
<svg onload="${LAUF}"><text>im svg</text></svg>
<iframe src="https://fremd.example/" srcdoc="<script>${LAUF}</script>"></iframe>
<form action="https://fremd.example/"><input value="Eingabe"><button formaction="javascript:${LAUF}">Senden</button></form>
<template><p>in Vorlage</p><template><img src=x onerror="${LAUF}"><p>tief verschachtelt</p></template></template>
<noscript><p>noscript-Text</p></noscript>
<object data="https://fremd.example/x.swf">objekt</object>
<script type="application/json" id="rowboat-konzept">{"art":"konzept","bezuege":["[[Marke/Marke]]"]}</script>
<ul><li>eins</li><li>zwei</li></ul>
<div><span onclick="${LAUF}">im span</span></div>
</body></html>`

function alleTags(knoten: LeseKnoten[]): string[] {
  return knoten.flatMap((n) => (n.k === 'el' ? [n.tag, ...alleTags(n.kinder)] : []))
}

function alleTexte(knoten: LeseKnoten[]): string {
  return knoten.map((n) => (n.k === 'text' ? n.v : alleTexte(n.kinder))).join('')
}

describe('lesefassung (Datenbaum)', () => {
  const baum = lesefassung(FEINDLICH)
  const text = alleTexte(baum)

  it('behält Text und Grundformat aus der Erlaubnisliste', () => {
    expect(text).toContain('Überschrift')
    expect(text).toContain('Absatz mit fett und kursiv.')
    expect(text).toContain('eins')
    expect(text).toContain('im span')
    const tags = new Set(alleTags(baum))
    for (const t of ['h1', 'p', 'strong', 'em', 'ul', 'li', 'div']) expect(tags.has(t as never), t).toBe(true)
  })

  it('kennt nur Tags der Erlaubnisliste und Knoten ohne Attribute', () => {
    const erlaubt = new Set(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div', 'ul', 'ol', 'li', 'dl', 'dt', 'dd', 'strong', 'em', 'u', 's', 'br', 'hr', 'blockquote', 'pre', 'code', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td'])
    for (const t of alleTags(baum)) expect(erlaubt.has(t), t).toBe(true)
    const pruefe = (k: LeseKnoten[]) => k.forEach((n) => { expect(Object.keys(n).sort()).toEqual(n.k === 'el' ? ['k', 'kinder', 'tag'] : ['k', 'v']); if (n.k === 'el') pruefe(n.kinder) })
    pruefe(baum)
  })

  it('nimmt Skripte, Kopf (base, meta refresh, link), svg, iframe, Formulare, object und Vorlagen samt Inhalt heraus', () => {
    for (const weg of ['__lesefassungLauf', 'im svg', 'Eingabe', 'Senden', 'in Vorlage', 'tief verschachtelt', 'noscript-Text', 'objekt', 'rowboat-konzept', 'Marke/Marke', 'fremd.example', 'refresh']) {
      expect(text.includes(weg), weg).toBe(false)
    }
  })

  it('Links: nur http(s)/mailto als Text in Klammern, javascript: (auch versteckt) ohne Adresse', () => {
    expect(text).toContain('Guter Link (https://a.example/x)')
    expect(text).toContain('Böser Link')
    expect(text).toContain('Noch einer')
    expect(text.toLowerCase()).not.toContain('javascript')
    expect(linkText('javascript:alert(1)')).toBeNull()
    expect(linkText('java\nscript:alert(1)')).toBeNull()
    expect(linkText('data:text/html,<script>1</script>')).toBeNull()
    expect(linkText('mailto:a@b.example')).toBe('mailto:a@b.example')
    expect(linkText(null)).toBeNull()
  })

  it('Bilder werden zum Alternativtext, ohne Alt verschwinden sie', () => {
    expect(text).toContain('[Bild: Ein Bild]')
    expect(text.match(/\[Bild/g)).toHaveLength(1)
  })

  it('kaputtes oder leeres HTML gibt einen leeren oder reinen Textbaum', () => {
    expect(lesefassung('')).toEqual([])
    expect(alleTexte(lesefassung('<p>offen <b>nie zu'))).toBe('offen nie zu')
  })

  it('sehr tiefe Verschachtelung bricht nicht', () => {
    const tief = '<div>'.repeat(5000) + 'Kern' + '</div>'.repeat(5000)
    expect(() => lesefassung(tief)).not.toThrow()
  })
})

describe('KonzeptLesefassung (gezeichnet)', () => {
  it('führt nichts aus, setzt kein base/meta ins Dokument und zeichnet keine Links, Bilder oder Rahmen', async () => {
    const vorher = window.location.href
    const { container } = render(<KonzeptLesefassung html={FEINDLICH} />)
    expect(await screen.findByText('Überschrift')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 50))
    expect(window.__lesefassungLauf).toBeUndefined()
    expect(window.location.href).toBe(vorher)
    expect(document.querySelector('base, meta[http-equiv]')).toBeNull()
    for (const sel of ['a', 'img', 'iframe', 'script', 'style', 'svg', 'form', 'input', 'button', 'object', 'template', 'link']) {
      expect(container.querySelector(sel), sel).toBeNull()
    }
    for (const el of Array.from(container.querySelectorAll('*'))) {
      for (const a of el.getAttributeNames()) {
        expect(a.startsWith('on'), `${el.localName}[${a}]`).toBe(false)
        expect(['style', 'href', 'src'].includes(a), `${el.localName}[${a}]`).toBe(false)
      }
    }
    expect(screen.getByText(/Lesefassung/)).toBeInTheDocument()
    // Bezüge aus dem Datenblock erscheinen als Text
    expect(screen.getByText('[[Marke/Marke]]')).toBeInTheDocument()
  })

  it('zeigt den Datenblock eines Videokonzepts als Text', () => {
    const daten = {
      art: 'videokonzept',
      bezuege: [],
      video: {
        thema: 'Erfundenes Thema',
        zielgruppe: 'Testgruppe',
        minuten: 3,
        hook: 'Erster Satz',
        kernaussage: 'Die Aussage',
        stufen: [{ name: 'Einstieg', szenen: [{ kurz: 'Szene eins', bildart: 'slide' }, { kurz: 'Szene zwei', bildart: 'clip', notiz: 'Notiz zwei' }] }],
        abschluss: 'Nächster Schritt',
        auftrag: null,
      },
    }
    const html = `<!doctype html><title>V</title><script type="application/json" id="rowboat-konzept">${JSON.stringify(daten)}</script><main><h1>V</h1><div id="inhalt"></div></main><script>${LAUF}</script>`
    render(<KonzeptLesefassung html={html} />)
    for (const t of ['Erfundenes Thema', 'Testgruppe', 'Erster Satz', 'Die Aussage', 'Einstieg', 'Szene eins', 'Szene zwei', 'Notiz zwei', 'Nächster Schritt']) {
      expect(screen.getByText(t, { exact: false }), t).toBeInTheDocument()
    }
    expect(screen.getByText(/Folie/)).toBeInTheDocument()
    expect(window.__lesefassungLauf).toBeUndefined()
  })
})

describe('Lesefassung: Gezeichnet | Lesefassung', () => {
  const HTML = '<html><body><h1>Quitte</h1></body></html>'
  const setzeIpc = (invoke: (channel: string, args: unknown) => Promise<unknown>) => {
    ;(window as unknown as { ipc: { invoke: typeof invoke } }).ipc = { invoke }
  }
  afterEach(() => {
    delete (window as unknown as { ipc?: unknown }).ipc
  })

  it('kein Knopf „In Rowboat öffnen" mehr', () => {
    setzeIpc(async () => ({ gezeigt: true }))
    render(<KonzeptLesefassung html={HTML} path="knowledge/a.html" />)
    expect(screen.queryByRole('button', { name: 'In Rowboat öffnen' })).toBeNull()
  })

  it('ohne Pfad kein Umschalter und kein Aufruf', () => {
    const calls: unknown[] = []
    setzeIpc(async (...a) => {
      calls.push(a)
      return { gezeigt: true }
    })
    render(<KonzeptLesefassung html={HTML} />)
    expect(screen.queryByRole('button', { name: 'Gezeichnet' })).toBeNull()
    expect(calls).toEqual([])
  })

  it('beim Öffnen wird einmal gezeichnet, nur der Pfad geht hinaus', async () => {
    const calls: Array<[string, unknown]> = []
    setzeIpc(async (channel, args) => {
      calls.push([channel, args])
      return { gezeigt: true }
    })
    const { rerender } = render(<KonzeptLesefassung html={HTML} path="knowledge/Konzepte/Quitte.html" />)
    await waitFor(() => expect(calls.length).toBe(1))
    rerender(<KonzeptLesefassung html={HTML + '<p>neu</p>'} path="knowledge/Konzepte/Quitte.html" />)
    expect(calls).toEqual([['konzept:gezeichnetZeigen', { path: 'knowledge/Konzepte/Quitte.html' }]])
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('bereitgehaltenes Konzept wieder vorn (A → B → A): A wird erneut gezeichnet, im Hintergrund nie', async () => {
    const pfade: unknown[] = []
    setzeIpc(async (_channel, args) => {
      pfade.push((args as { path: string }).path)
      return { gezeigt: true }
    })
    const A = 'knowledge/Konzepte/A.html'
    const B = 'knowledge/Konzepte/B.html'
    // Wie im Zwischenspeicher der Ansichten: beide bleiben eingehängt, nur eine ist vorn.
    const Beide = ({ vorn }: { vorn: string }) => (
      <>
        <KonzeptLesefassung html={HTML} path={A} active={vorn === A} />
        <KonzeptLesefassung html={HTML} path={B} active={vorn === B} />
      </>
    )
    const { rerender } = render(<Beide vorn={A} />)
    await waitFor(() => expect(pfade).toEqual([A]))
    rerender(<Beide vorn={B} />)
    await waitFor(() => expect(pfade).toEqual([A, B]))
    rerender(<Beide vorn={A} />)
    await waitFor(() => expect(pfade).toEqual([A, B, A]))
    await new Promise((r) => setTimeout(r, 0))
    expect(pfade).toEqual([A, B, A])
  })

  it('der Umschalter: Lesefassung ist gewählt, Gezeichnet zeichnet erneut', async () => {
    const calls: unknown[] = []
    setzeIpc(async (...a) => {
      calls.push(a)
      return { gezeigt: true }
    })
    render(<KonzeptLesefassung html={HTML} path="knowledge/a.html" />)
    const gruppe = screen.getByRole('group', { name: 'Ansicht' })
    expect(gruppe).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Lesefassung' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Gezeichnet' })).toHaveAttribute('aria-pressed', 'false')
    await waitFor(() => expect(calls.length).toBe(1))
    fireEvent.click(screen.getByRole('button', { name: 'Gezeichnet' }))
    await waitFor(() => expect(calls.length).toBe(2))
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull())
  })

  it('der Umschalter steht direkt hinter dem Text, nicht am rechten Rand', () => {
    setzeIpc(async () => ({ gezeigt: true }))
    render(<KonzeptLesefassung html={HTML} path="knowledge/a.html" />)
    const text = screen.getByText(/Lesefassung: Skripte/)
    expect(text.className).not.toContain('flex-1')
    expect(text.nextElementSibling).toBe(screen.getByRole('group', { name: 'Ansicht' }))
  })

  it('im eigenen Rowboat-Fenster: still beim Öffnen, Hinweis nur von Hand', async () => {
    setzeIpc(async () => ({ gezeigt: false }))
    render(<KonzeptLesefassung html={HTML} path="knowledge/a.html" />)
    await new Promise((r) => setTimeout(r, 0))
    expect(screen.queryByRole('status')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Gezeichnet' }))
    expect(await screen.findByText(ZEICHNEN_HINWEIS.eigenesFenster)).toBeInTheDocument()
  })

  it('Fehler: Rückfall auf die Lesefassung mit einem Satz', async () => {
    setzeIpc(async () => {
      throw new Error('weg')
    })
    render(<KonzeptLesefassung html={HTML} path="knowledge/a.html" />)
    expect(await screen.findByText(ZEICHNEN_HINWEIS.fehler)).toBeInTheDocument()
    expect(screen.getByTestId('konzept-lesefassung')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Quitte' })).toBeInTheDocument()
  })
})

describe('lose Nummern vor Blöcken', () => {
  /** Erster Text eines Elements mit diesem Tag, irgendwo im Baum. */
  function ersterText(baum: LeseKnoten[], tag: string): string[] {
    const aus: string[] = []
    const gehe = (ks: LeseKnoten[]) => {
      for (const k of ks) {
        if (k.k !== 'el') continue
        if (k.tag === tag) {
          const t = k.kinder.find((c) => c.k === 'text')
          aus.push(t && t.k === 'text' ? t.v : '')
        }
        gehe(k.kinder)
      }
    }
    gehe(baum)
    return aus
  }

  // So zeichnen Konzeptseiten nummerierte Kacheln: das Abzeichen ist ein eigenes Element vor der Überschrift.
  const KACHELN = `<div class="kacheln">
<div class="kachel"><span class="nr">1</span><h3>Ahorn</h3><p>Erste Kachel.</p></div>
<div class="kachel"><span class="nr">2</span>
  <h3>Birke</h3><p>Zweite Kachel.</p></div>
<div class="kachel"><span class="nr">3.</span><h3>Eibe</h3><p>Dritte Kachel.</p></div>
</div>`

  it('zieht die Nummer an den Anfang der folgenden Überschrift', () => {
    expect(ersterText(lesefassung(KACHELN), 'h3')).toEqual(['1. ', '2. ', '3. '])
  })

  it('in der Ansicht steht die Nummer in derselben Zeile wie der Titel', () => {
    render(<KonzeptLesefassung html={KACHELN} />)
    expect(screen.getByRole('heading', { name: '1. Ahorn' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '3. Eibe' })).toBeInTheDocument()
    expect(screen.queryByText('2')).toBeNull()
  })

  it('auch zwischen zwei Blöcken und mit Buchstaben-Marke', () => {
    const baum = lesefassung('<div><h2>Teil</h2><span>B)</span><p>Absatz</p></div>')
    expect(ersterText(baum, 'p')).toEqual(['B) '])
  })

  it('lässt Nummern im Fließtext, Wörter und Nummern vor Inline-Text in Ruhe', () => {
    expect(ersterText(lesefassung('<p>Seite <span>3</span> lesen</p>'), 'p')).toEqual(['Seite '])
    expect(ersterText(lesefassung('<div><span>Ok</span><h3>Titel</h3></div>'), 'h3')).toEqual(['Titel'])
    expect(ersterText(lesefassung('<div><span>1234</span><h3>Titel</h3></div>'), 'h3')).toEqual(['Titel'])
    const inline = lesefassung('<div><span>1</span><strong>fett</strong></div>')
    expect(ersterText(inline, 'strong')).toEqual(['fett'])
    expect(JSON.stringify(inline)).toContain('"v":"1"')
  })
})
