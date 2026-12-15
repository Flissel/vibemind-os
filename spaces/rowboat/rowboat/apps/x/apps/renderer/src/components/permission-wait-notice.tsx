import * as React from 'react'
import { ShieldAlertIcon } from 'lucide-react'
import { permissionWaitNotice, type PermissionWait } from '@/lib/session-chat/permission-wait'

const TICK_MS = 60_000

// Shown next to the permission cards once a run has waited on them past the
// deadline (PERMISSION_WAIT_NOTICE_MINUTES). Purely informative: the run stays
// open and nothing is answered for the human. It re-reads the clock once a
// minute while a wait is open, so it appears without a new turn event; no
// timer runs otherwise. `now` is injectable for tests.
export function PermissionWaitNotice({
  wait,
  now = Date.now,
}: {
  wait: PermissionWait | null | undefined
  now?: () => number
}) {
  const [nowMs, setNowMs] = React.useState(now)
  const since = wait?.since
  React.useEffect(() => {
    setNowMs(now())
    if (!since) return
    const timer = setInterval(() => setNowMs(now()), TICK_MS)
    return () => clearInterval(timer)
  }, [since, now])

  const text = permissionWaitNotice(wait, nowMs)
  if (!text) return null
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-900 dark:text-amber-200"
    >
      <ShieldAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>{text}</span>
    </div>
  )
}
