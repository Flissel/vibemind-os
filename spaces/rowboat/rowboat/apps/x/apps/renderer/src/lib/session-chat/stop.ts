import type { QueuedSessionMessage } from '@x/shared/src/sessions.js'

export type StopTurnResult =
  | { kind: 'stopped'; dequeued: QueuedSessionMessage[] }
  | { kind: 'nothing-to-stop' }
  | { kind: 'failed'; message: string }

// The composer's Stop, minus React: stop the session's latest turn (a run
// waiting on a permission included) and report what happened, so the caller
// can clear its "stopping" state in every case and show a failure instead of
// leaving the button stuck on a silent error.
export async function stopLatestTurn(chat: {
  currentTurnId: () => string | null
  stop: () => Promise<QueuedSessionMessage[]>
}): Promise<StopTurnResult> {
  if (!chat.currentTurnId()) return { kind: 'nothing-to-stop' }
  try {
    return { kind: 'stopped', dequeued: await chat.stop() }
  } catch (error) {
    return { kind: 'failed', message: error instanceof Error ? error.message : String(error) }
  }
}
