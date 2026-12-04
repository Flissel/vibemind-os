// VibeMind addition: optional global hook for a host that runs this renderer
// itself (VibeMind). The host's preload may set window.vibemind before the
// renderer starts; it is read once. Without it every getter returns the
// original value, byte for byte, and the UI behaves exactly as upstream.

export type VibemindHaken = {
  produkt?: string
  space?: { id: string; name: string }
  agentId?: string
  begruessung?: string
}

declare global {
  interface Window {
    vibemind?: VibemindHaken
  }
}

const ORIGINAL_PRODUKT = 'Rowboat'
const ORIGINAL_AGENT_ID = 'copilot'
const ORIGINAL_BEGRUESSUNG = 'What are we working on?'

function text(wert: unknown): string | undefined {
  return typeof wert === 'string' && wert.trim() !== '' ? wert : undefined
}

/** Keeps only well-formed fields; anything else falls back to the original. */
export function liesVibemindHaken(roh: unknown): VibemindHaken {
  if (typeof roh !== 'object' || roh === null) return {}
  const quelle = roh as Record<string, unknown>
  const haken: VibemindHaken = {}
  const produkt = text(quelle.produkt)
  if (produkt) haken.produkt = produkt
  const agentId = text(quelle.agentId)
  if (agentId) haken.agentId = agentId
  const begruessung = text(quelle.begruessung)
  if (begruessung) haken.begruessung = begruessung
  if (typeof quelle.space === 'object' && quelle.space !== null) {
    const space = quelle.space as Record<string, unknown>
    const id = text(space.id)
    const name = text(space.name)
    if (id && name) haken.space = { id, name }
  }
  return haken
}

let gelesen: VibemindHaken | undefined

export function vibemindHaken(): VibemindHaken {
  if (gelesen === undefined) {
    gelesen = liesVibemindHaken(typeof window === 'undefined' ? undefined : window.vibemind)
  }
  return gelesen
}

/** Tests only: read window.vibemind again on the next call. */
export function vibemindHakenZuruecksetzen(): void {
  gelesen = undefined
}

export function produktName(): string {
  return vibemindHaken().produkt ?? ORIGINAL_PRODUKT
}

/** The text with "Rowboat" replaced by the host's product name, if one is set. */
export function mitProdukt(original: string): string {
  const produkt = vibemindHaken().produkt
  return produkt ? original.replace(/\bRowboat\b/g, () => produkt) : original
}

export function agentIdVorgabe(): string {
  return vibemindHaken().agentId ?? ORIGINAL_AGENT_ID
}

export function begruessung(): string {
  const haken = vibemindHaken()
  if (haken.begruessung) return haken.begruessung
  if (haken.space) return `What are we working on in ${haken.space.name}?`
  return ORIGINAL_BEGRUESSUNG
}

/** Window title from the hook, or undefined to keep index.html's title. */
export function fensterTitel(): string | undefined {
  const haken = vibemindHaken()
  const teile = [haken.space?.name, haken.produkt].filter((t): t is string => Boolean(t))
  return teile.length > 0 ? teile.join(' – ') : undefined
}
