// VibeMind: Leuchtrand um hervorgehobene Knoten (Konzepte) in der 3D-Ansicht. Eine zweite, größere, halbtransparente
// Kugel in der Knotenfarbe, additiv gemischt: von jedem Blickwinkel sichtbar, ohne das Layout zu ändern. Die Bibliothek
// hängt sie mit nodeThreeObjectExtend an die übliche Kugel; alle anderen Knoten bekommen nichts (Standardkugel).
import { AdditiveBlending, Color, Mesh, MeshBasicMaterial, SphereGeometry } from 'three'
import type { Graph3dNode } from './graph-hierarchy'

/** Gleich der Voreinstellung von react-force-graph-3d; die Ansicht setzt ihn ausdrücklich, damit beides passt. */
export const NODE_REL_SIZE_3D = 4
/** Radius des Rands im Verhältnis zur Knotenkugel. */
export const LEUCHTRAND_FAKTOR = 1.7
export const LEUCHTRAND_DECKKRAFT = 0.28

/** Radius der Knotenkugel wie in der Bibliothek: Kubikwurzel des Werts mal nodeRelSize. */
export function kugelRadius(val: number, relSize: number = NODE_REL_SIZE_3D): number {
  return Math.cbrt(Math.max(val, 0)) * relSize
}

/**
 * three versteht hsl nur mit Kommas; die Graphfarben sind in der Leerzeichen-Schreibweise („hsl(262 62% 64%)"), die
 * die Bibliothek selbst (tinycolor) liest. Ohne Umschreiben würde der Rand weiß.
 */
export function threeFarbe(css: string): string {
  const m = /^hsl\(\s*([\d.]+)\s+([\d.]+%)\s+([\d.]+%)\s*\)$/.exec(css.trim())
  return m ? `hsl(${m[1]}, ${m[2]}, ${m[3]})` : css
}

/** Der Rand für einen hervorgehobenen Knoten, sonst undefined (die Bibliothek zeichnet dann nur die Standardkugel). */
export function leuchtrand(node: Pick<Graph3dNode, 'val' | 'color' | 'hervorgehoben'>): Mesh | undefined {
  if (!node.hervorgehoben) return undefined
  const material = new MeshBasicMaterial({
    color: new Color(threeFarbe(node.color)),
    transparent: true,
    opacity: LEUCHTRAND_DECKKRAFT,
    blending: AdditiveBlending,
    depthWrite: false, // der Rand verdeckt weder die eigene Kugel noch Nachbarn
  })
  const rand = new Mesh(new SphereGeometry(kugelRadius(node.val) * LEUCHTRAND_FAKTOR, 24, 16), material)
  rand.name = 'leuchtrand'
  return rand
}
