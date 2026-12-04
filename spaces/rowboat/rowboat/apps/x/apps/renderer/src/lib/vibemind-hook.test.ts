// VibeMind addition: the optional window.vibemind hook. Without it every
// getter returns the original text, byte for byte.
import { afterEach, describe, expect, it } from 'vitest'
import {
  agentIdVorgabe,
  begruessung,
  fensterTitel,
  liesVibemindHaken,
  mitProdukt,
  produktName,
  vibemindHakenZuruecksetzen,
} from './vibemind-hook'

function setzeHaken(wert: unknown) {
  ;(window as unknown as { vibemind?: unknown }).vibemind = wert
  vibemindHakenZuruecksetzen()
}

afterEach(() => {
  delete (window as unknown as { vibemind?: unknown }).vibemind
  vibemindHakenZuruecksetzen()
})

describe('ohne window.vibemind', () => {
  it('bleibt alles wie im Original', () => {
    setzeHaken(undefined)
    expect(produktName()).toBe('Rowboat')
    expect(agentIdVorgabe()).toBe('copilot')
    expect(begruessung()).toBe('What are we working on?')
    expect(fensterTitel()).toBeUndefined()
    const text = 'Rowboat needs camera access for Rowboat.'
    expect(mitProdukt(text)).toBe(text)
  })
})

describe('mit window.vibemind', () => {
  it('ersetzt Produktname, Agent und Begruessung', () => {
    setzeHaken({
      produkt: 'Beispielprodukt',
      space: { id: 'beispiel-space', name: 'Beispielraum' },
      agentId: 'spaces/beispiel-space',
      begruessung: 'Womit fangen wir an?',
    })
    expect(produktName()).toBe('Beispielprodukt')
    expect(agentIdVorgabe()).toBe('spaces/beispiel-space')
    expect(begruessung()).toBe('Womit fangen wir an?')
    expect(fensterTitel()).toBe('Beispielraum – Beispielprodukt')
    expect(mitProdukt('Welcome to Rowboat')).toBe('Welcome to Beispielprodukt')
    expect(mitProdukt('Rowboat needs camera access for Rowboat.')).toBe(
      'Beispielprodukt needs camera access for Beispielprodukt.',
    )
  })

  it('nimmt ohne eigene Begruessung eine Fassung mit dem Space-Namen', () => {
    setzeHaken({ space: { id: 'beispiel-space', name: 'Beispielraum' } })
    expect(begruessung()).toBe('What are we working on in Beispielraum?')
    expect(produktName()).toBe('Rowboat')
    expect(fensterTitel()).toBe('Beispielraum')
  })

  it('setzt den Produktnamen woertlich ein, auch mit Ersetzungszeichen', () => {
    setzeHaken({ produkt: '$& und $1' })
    expect(mitProdukt('Talk to Rowboat')).toBe('Talk to $& und $1')
    expect(fensterTitel()).toBe('$& und $1')
  })

  it('ignoriert leere oder falsch getypte Felder', () => {
    setzeHaken({ produkt: '  ', agentId: 42, begruessung: '', space: { id: 'nur-id' } })
    expect(produktName()).toBe('Rowboat')
    expect(agentIdVorgabe()).toBe('copilot')
    expect(begruessung()).toBe('What are we working on?')
    expect(fensterTitel()).toBeUndefined()
    expect(liesVibemindHaken('kein Objekt')).toEqual({})
    expect(liesVibemindHaken(null)).toEqual({})
  })

  it('liest den Haken nur einmal', () => {
    setzeHaken({ produkt: 'Erstes' })
    expect(produktName()).toBe('Erstes')
    ;(window as unknown as { vibemind?: unknown }).vibemind = { produkt: 'Zweites' }
    expect(produktName()).toBe('Erstes')
  })
})
