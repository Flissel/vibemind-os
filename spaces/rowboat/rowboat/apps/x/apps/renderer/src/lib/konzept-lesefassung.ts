// Lesefassung eines Konzepts, wenn kein Gastbereich eingerichtet ist (eingebettete Ansicht, z. B. in VibeMind):
// nur Text und Grundformat, nichts wird ausgeführt und nichts geladen.
//
// DOMParser erzeugt ein Dokument ohne Browsing-Kontext: Skripte laufen nicht, Bilder, Stile, <base> und
// <meta refresh> wirken nicht. Aus dem Dokument entsteht ein reiner Datenbaum (Tag aus einer Erlaubnisliste oder
// Text, keine Attribute), den die Ansicht mit React zeichnet – nie als HTML. Links werden zu Text mit der Adresse
// in Klammern (nur http/https/mailto), Bilder zu ihrem Alternativtext.

export type LeseTag =
  | 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6'
  | 'p' | 'div' | 'ul' | 'ol' | 'li' | 'dl' | 'dt' | 'dd'
  | 'strong' | 'em' | 'u' | 's' | 'br' | 'hr'
  | 'blockquote' | 'pre' | 'code'
  | 'table' | 'thead' | 'tbody' | 'tfoot' | 'tr' | 'th' | 'td'

export type LeseKnoten = { k: 'text'; v: string } | { k: 'el'; tag: LeseTag; kinder: LeseKnoten[] }

/** Quelltag -> Lesetag. Was hier fehlt und nicht in WEG steht, ist durchlässig (nur der Inhalt zählt). */
const ERLAUBT: Record<string, LeseTag> = {
  h1: 'h1', h2: 'h2', h3: 'h3', h4: 'h4', h5: 'h5', h6: 'h6',
  p: 'p', ul: 'ul', ol: 'ol', li: 'li', dl: 'dl', dt: 'dt', dd: 'dd',
  strong: 'strong', b: 'strong', em: 'em', i: 'em', u: 'u', s: 's', del: 's',
  br: 'br', hr: 'hr', blockquote: 'blockquote', pre: 'pre', code: 'code', kbd: 'code', samp: 'code',
  table: 'table', thead: 'thead', tbody: 'tbody', tfoot: 'tfoot', tr: 'tr', th: 'th', td: 'td',
  // Blöcke, damit Absätze nicht zusammenlaufen
  div: 'div', section: 'div', article: 'div', main: 'div', header: 'div', footer: 'div', nav: 'div',
  aside: 'div', figure: 'div', figcaption: 'div', details: 'div', summary: 'div', address: 'div',
}

/** Samt Inhalt weg: ausführbar, ladend, eingebettet, Formulare, Vorlagen und alles aus dem Kopf. */
const WEG = new Set([
  'script', 'style', 'template', 'noscript', 'iframe', 'frame', 'frameset', 'object', 'embed', 'applet',
  'form', 'input', 'select', 'option', 'textarea', 'svg', 'math', 'canvas', 'audio', 'video', 'source', 'track',
  'picture', 'portal', 'link', 'meta', 'base', 'head', 'title', 'slot', 'dialog',
])

const MAX_TIEFE = 48
const MAX_KNOTEN = 20_000

/** Adresse eines Links als Text: nur http(s) und mailto, ohne Steuerzeichen, gekürzt; sonst null. */
export function linkText(href: string | null): string | null {
  if (href === null) return null
  // eslint-disable-next-line no-control-regex
  const roh = href.trim().replace(/[\u0000-\u001f\u007f]/g, '')
  if (!/^(https?:\/\/|mailto:)/i.test(roh)) return null
  return roh.length > 300 ? `${roh.slice(0, 300)}…` : roh
}

export function lesefassung(html: string): LeseKnoten[] {
  let doc: Document
  try {
    doc = new DOMParser().parseFromString(html, 'text/html')
  } catch {
    return []
  }
  let zaehler = 0

  function kinderVon(el: Node, tiefe: number): LeseKnoten[] {
    const aus: LeseKnoten[] = []
    for (const n of Array.from(el.childNodes)) {
      if (zaehler >= MAX_KNOTEN) break
      aus.push(...knoten(n, tiefe))
    }
    return aus
  }

  function knoten(n: Node, tiefe: number): LeseKnoten[] {
    zaehler += 1
    if (n.nodeType === 3) {
      const v = n.textContent ?? ''
      return v === '' ? [] : [{ k: 'text', v }]
    }
    if (n.nodeType !== 1 || tiefe > MAX_TIEFE) return []
    const el = n as Element
    const name = el.localName.toLowerCase()
    // Nur HTML-Elemente; fremde Namensräume (svg, math) sind schon über WEG raus.
    if (WEG.has(name) || el.namespaceURI !== 'http://www.w3.org/1999/xhtml') return []
    if (name === 'img') {
      const alt = (el.getAttribute('alt') ?? '').trim()
      return alt === '' ? [] : [{ k: 'text', v: `[Bild: ${alt}]` }]
    }
    const kinder = kinderVon(el, tiefe + 1)
    if (name === 'a') {
      const adresse = linkText(el.getAttribute('href'))
      return adresse === null ? kinder : [...kinder, { k: 'text', v: ` (${adresse})` }]
    }
    const tag = ERLAUBT[name]
    return tag === undefined ? kinder : [{ k: 'el', tag, kinder: tag === 'br' || tag === 'hr' ? [] : kinder }]
  }

  return doc.body ? kinderVon(doc.body, 0) : []
}
