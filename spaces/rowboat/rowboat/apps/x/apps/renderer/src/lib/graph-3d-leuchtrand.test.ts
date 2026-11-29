import { AdditiveBlending, Color, MeshBasicMaterial, SphereGeometry } from 'three'
import { describe, expect, it } from 'vitest'
import { LEUCHTRAND_FAKTOR, NODE_REL_SIZE_3D, kugelRadius, leuchtrand, threeFarbe } from './graph-3d-leuchtrand'

describe('Leuchtrand im 3D-Graphen', () => {
  it('nur hervorgehobene Knoten bekommen einen Rand', () => {
    expect(leuchtrand({ val: 5, color: 'hsl(10 50% 50%)' })).toBeUndefined()
    expect(leuchtrand({ val: 5, color: 'hsl(10 50% 50%)', hervorgehoben: false })).toBeUndefined()
    expect(leuchtrand({ val: 5, color: 'hsl(10 50% 50%)', hervorgehoben: true })).toBeDefined()
  })

  it('größer als die Kugel, halbtransparent, additiv, ohne Tiefenschreiben', () => {
    const rand = leuchtrand({ val: 8, color: 'hsl(262 62% 64%)', hervorgehoben: true })!
    const geo = rand.geometry as SphereGeometry
    expect(geo.parameters.radius).toBeCloseTo(kugelRadius(8) * LEUCHTRAND_FAKTOR, 6)
    expect(geo.parameters.radius).toBeGreaterThan(kugelRadius(8))
    const mat = rand.material as MeshBasicMaterial
    expect(mat.transparent).toBe(true)
    expect(mat.opacity).toBeGreaterThan(0)
    expect(mat.opacity).toBeLessThan(0.5)
    expect(mat.blending).toBe(AdditiveBlending)
    expect(mat.depthWrite).toBe(false)
  })

  it('in der Farbe des Knotens, auch in der Leerzeichen-Schreibweise', () => {
    const rand = leuchtrand({ val: 1, color: 'hsl(262 62% 64%)', hervorgehoben: true })!
    const erwartet = new Color('hsl(262, 62%, 64%)')
    expect((rand.material as MeshBasicMaterial).color.getHex()).toBe(erwartet.getHex())
    expect(erwartet.getHex()).not.toBe(0xffffff)
  })

  it('threeFarbe schreibt nur hsl mit Leerzeichen um', () => {
    expect(threeFarbe('hsl(24 82% 60%)')).toBe('hsl(24, 82%, 60%)')
    expect(threeFarbe('hsl(24, 82%, 60%)')).toBe('hsl(24, 82%, 60%)')
    expect(threeFarbe('#336699')).toBe('#336699')
  })

  it('Kugelradius wie in der Bibliothek: Kubikwurzel des Werts mal nodeRelSize', () => {
    expect(kugelRadius(8)).toBeCloseTo(2 * NODE_REL_SIZE_3D, 6)
    expect(kugelRadius(27, 2)).toBeCloseTo(6, 6)
  })
})
