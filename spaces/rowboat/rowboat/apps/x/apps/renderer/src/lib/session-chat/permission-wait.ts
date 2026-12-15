// A run waiting on a permission card is never ended or answered automatically.
// After this many minutes without an answer the chat only adds a clear notice
// next to the cards. The one place to change the deadline.
export const PERMISSION_WAIT_NOTICE_MINUTES = 15

// The permission wait of the latest turn: since its last turn_suspended, on
// these tools, for these paths / commands (derived in turn-view.ts).
export type PermissionWait = {
  since: string
  toolNames: string[]
  targets: string[]
}

const MINUTE_MS = 60_000

// The notice text once the wait is older than the deadline, else null.
export function permissionWaitNotice(
  wait: PermissionWait | null | undefined,
  nowMs: number,
  limitMinutes: number = PERMISSION_WAIT_NOTICE_MINUTES,
): string | null {
  if (!wait) return null
  const since = Date.parse(wait.since)
  if (Number.isNaN(since)) return null
  const minutes = Math.floor((nowMs - since) / MINUTE_MS)
  if (minutes < limitMinutes) return null
  const targets = wait.targets.length > 0 ? ` (${wait.targets.join(', ')})` : ''
  return (
    `Rowboat wartet seit ${minutes} Minuten auf deine Freigabe für ${wait.toolNames.join(', ')}${targets}. ` +
    'Es wurde nichts erlaubt. Beantworte die Karte oder stoppe den Lauf.'
  )
}
