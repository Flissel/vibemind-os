import { describe, it, expect } from 'vitest'
import { ipcSchemas, isPushChannel } from './ipc.js'
import { PUSH_CHANNELS } from './push-channels.js'
import {
  EMBED_MIRRORED_PUSH, EMBED_SENDER_PUSH, EMBED_WINDOW_PUSH, EMBED_HUMAN_ONLY_PUSH,
  isEmbedMirrored, isEmbedUnsupportedInvoke, isEmbedHumanOnlyPush,
} from './embed-channels.js'

const allPush = Object.keys(ipcSchemas)
  .filter((c) => isPushChannel(c as keyof typeof ipcSchemas))
  .sort()

describe('Einbettung: Push-Kanaele', () => {
  it('jeder Push-Kanal steht in genau einer Gruppe (neuer Kanal = Test rot, bitte einordnen)', () => {
    const all = [...EMBED_MIRRORED_PUSH, ...EMBED_SENDER_PUSH, ...EMBED_WINDOW_PUSH]
    expect(new Set(all).size).toBe(all.length)
    expect([...all].sort()).toEqual(allPush)
  })
  it('alle Broadcast-Kanaele des rowboat-server erreichen die Einbettung', () => {
    for (const c of PUSH_CHANNELS) {
      expect([...EMBED_MIRRORED_PUSH, ...EMBED_SENDER_PUSH]).toContain(c)
    }
  })
  it('isEmbedMirrored nur fuer gespiegelte Kanaele', () => {
    expect(isEmbedMirrored('runs:events')).toBe(true)
    expect(isEmbedMirrored('spaces:events')).toBe(true)
    expect(isEmbedMirrored('voice:tts-chunk')).toBe(false)
    expect(isEmbedMirrored('quick-ask:submit')).toBe(false)
    expect(isEmbedMirrored('gibt-es-nicht')).toBe(false)
  })
  it('Terminal-Ausgabe ist nur fuer Menschen und bleibt gespiegelt', () => {
    expect([...EMBED_HUMAN_ONLY_PUSH]).toEqual(['terminal:data', 'terminal:exit'])
    for (const c of EMBED_HUMAN_ONLY_PUSH) expect(isEmbedMirrored(c), c).toBe(true)
    expect(isEmbedHumanOnlyPush('terminal:data')).toBe(true)
    expect(isEmbedHumanOnlyPush('terminal:exit')).toBe(true)
    expect(isEmbedHumanOnlyPush('sessions:events')).toBe(false)
    expect(isEmbedHumanOnlyPush('gibt-es-nicht')).toBe(false)
  })
  it('Browser-Bereich und Video-Popout sind eingebettet nicht verfuegbar', () => {
    expect(isEmbedUnsupportedInvoke('browser:setVisible')).toBe(true)
    expect(isEmbedUnsupportedInvoke('video:setPopout')).toBe(true)
    expect(isEmbedUnsupportedInvoke('workspace:readFile')).toBe(false)
    expect(isEmbedUnsupportedInvoke('app:getVersions')).toBe(false)
  })
})
