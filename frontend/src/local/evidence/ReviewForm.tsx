import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { projectBusyNotice, type ReviewSubmission } from '../api'

type DecisionChoice = Pick<ReviewSubmission, 'choice' | 'action'>
export type ReviewChoice = DecisionChoice & Pick<ReviewSubmission, 'reason'>

export type Option = DecisionChoice & {
  label: string
  evidence?: ReactNode
}

export type CaseProps = {
  onSave?: (choice: ReviewChoice) => void
  submitted?: string
  disabled: boolean
}

function showPending(message: HTMLParagraphElement | null) {
  message?.parentElement?.scrollIntoView({ block: 'nearest' })
}

function showRetry(button: HTMLButtonElement | null) {
  if (
    !button ||
    (!document.activeElement?.matches('body, main') && document.activeElement !== button)
  )
    return
  button.focus({ preventScroll: true })
  button.parentElement?.scrollIntoView({ block: 'nearest' })
}

export function DecisionForm({
  label,
  children,
  options,
  onSave,
  submitted,
  disabled,
}: CaseProps & { label: string; children?: ReactNode; options: Option[] }) {
  const title = useId()
  const [picked, setPicked] = useState<number>()
  const [reason, setReason] = useState('')
  const option = picked === undefined ? undefined : options[picked]
  const showStatus = option && option.choice === submitted
  const valid = !!option && !!reason.trim()
  const card = 'space-y-3 rounded-lg border bg-panel p-4'

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!disabled && valid && option) {
      onSave?.({ choice: option.choice, action: option.action, reason: reason.trim() })
    }
  }

  const evidence = (
    <>
      {children}
      <ul className="space-y-2">
        {options.map((option, index) => (
          <li key={index} className="space-y-2 rounded-md border bg-background p-3">
            {onSave ? (
              <label className="flex items-center gap-2 font-medium">
                <input
                  type="radio"
                  name="alternative"
                  required
                  value={index}
                  checked={picked === index}
                  onChange={() => setPicked(index)}
                />
                {option.label}
              </label>
            ) : (
              <p className="font-medium">{option.label}</p>
            )}
            {option.evidence}
          </li>
        ))}
      </ul>
    </>
  )
  if (!onSave)
    return (
      <section aria-labelledby={title} className={card}>
        <h2 id={title}>{label}</h2>
        {evidence}
      </section>
    )
  return (
    <form aria-labelledby={title} className={card} onSubmit={save}>
      <h2 id={title}>{label}</h2>
      <fieldset className="space-y-3 disabled:opacity-70" disabled={disabled}>
        <legend className="sr-only">Choose and explain a decision</legend>
        {evidence}
        <label className="grid gap-1 font-medium">
          Reason
          <input
            type="text"
            name="reason"
            className="w-full rounded-md border bg-background px-3 py-2 font-normal"
            maxLength={512}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="Why does this evidence fit the execution?"
            required
          />
        </label>
        <div className="space-y-2">
          <Button
            type="submit"
            disabled={disabled || !valid}
            ref={showStatus && !disabled ? showRetry : undefined}
          >
            Save decision
          </Button>
          {showStatus &&
            (disabled ? (
              <p ref={showPending} role="status">
                Saving decision…
              </p>
            ) : (
              <p className="text-warning" role="alert">
                {projectBusyNotice}
              </p>
            ))}
        </div>
      </fieldset>
    </form>
  )
}
