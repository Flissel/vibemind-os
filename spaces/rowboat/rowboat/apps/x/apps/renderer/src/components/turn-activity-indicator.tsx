import { Shimmer } from '@/components/ai-elements/shimmer'

// While the run is parked on the human (a permission card or an ask-human
// question) it is not working: say what it waits for instead.
const WAITING_TEXT = {
  permission: 'Wartet auf deine Freigabe',
  answer: 'Wartet auf deine Antwort',
} as const

export function TurnActivityIndicator({
  isReasoning,
  waitingOn = null,
}: {
  isReasoning: boolean
  waitingOn?: keyof typeof WAITING_TEXT | null
}) {
  if (waitingOn) {
    return (
      <div role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <span className="relative inline-flex size-2 rounded-full bg-amber-500" aria-hidden="true" />
        <span>{WAITING_TEXT[waitingOn]}</span>
      </div>
    )
  }

  if (isReasoning) {
    return <div role="status"><Shimmer duration={1}>Thinking...</Shimmer></div>
  }

  return (
    <div role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <span className="relative flex size-2" aria-hidden="true">
        <span className="absolute inline-flex size-full animate-ping rounded-full bg-current opacity-40" />
        <span className="relative inline-flex size-2 rounded-full bg-current" />
      </span>
      <span>Working...</span>
    </div>
  )
}
