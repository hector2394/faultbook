import { memo } from 'react'
import { itemHref } from '@/local/itemRoutes'
import type { Label, Mode } from './session'

type Row = {
  note: Label
  groups: Mode[]
  checked: boolean
  visible: boolean
}

type Controls = {
  project: string
  toggle: (id: number, checked: boolean) => void
}

type Props = Controls & { rows: Row[] }

// Saves return a fresh copy of the full history, including unchanged notes.
function sameRow(a: Row, b: Row) {
  return (
    a.visible === b.visible &&
    a.checked === b.checked &&
    a.note.id === b.note.id &&
    a.note.note === b.note.note &&
    a.note.execution === b.note.execution &&
    (a.groups === b.groups ||
      (a.groups.length === b.groups.length &&
        a.groups.every(
          (mode, i) => mode.id === b.groups[i]?.id && mode.name === b.groups[i]?.name,
        )))
  )
}

function sameBlock(a: Props, b: Props) {
  return (
    a.project === b.project &&
    a.toggle === b.toggle &&
    a.rows.length === b.rows.length &&
    a.rows.every((row, i) => sameRow(row, b.rows[i]!))
  )
}

const Note = memo(function Note({
  note,
  project,
  groups,
  checked,
  toggle,
}: Controls & Omit<Row, 'visible'>) {
  // Matching fragments on boxless labels avoid both a page search per link and a scroll before navigation.
  const href = itemHref(project, note.execution)
  const badges = groups.map((mode) => (
    <span
      key={mode.id}
      className="badge col-start-2 max-w-full justify-self-start bg-accent whitespace-normal text-link"
    >
      {mode.name}
    </span>
  ))
  return (
    <>
      <label className="contents" id={href.slice(1)}>
        <input
          type="checkbox"
          className="row-span-2 mt-1 size-4 scroll-my-4 self-start"
          id={'note-' + note.id}
          aria-labelledby={'note-text-' + note.id}
          checked={checked}
          onChange={(event) => toggle(note.id, event.target.checked)}
        />
        <span
          id={'note-text-' + note.id}
          className="col-start-2 row-start-2 block cursor-pointer whitespace-pre-wrap"
        >
          {note.note}
        </span>
      </label>
      <a
        className="col-start-2 row-start-1 block w-fit scroll-my-4 text-xs text-link hover:underline"
        href={href}
      >
        {'Inspect trace #' + note.execution}
      </a>
      {badges.length > 1 ? (
        <div className="col-start-2 flex min-w-0 flex-wrap gap-1">{badges}</div>
      ) : (
        badges[0]
      )}
    </>
  )
})

export const NoteBlock = memo(function NoteBlock({ rows, project, toggle }: Props) {
  const count = rows.filter((row) => row.visible).length
  return (
    <div
      hidden={!count}
      className="space-y-4 [content-visibility:auto]"
      style={{ containIntrinsicBlockSize: `auto ${count * 5}rem` }}
    >
      {rows.map(({ note, groups, checked, visible }) => (
        <div
          key={note.id}
          hidden={count > 0 && !visible}
          className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 border-b pb-4"
        >
          <Note note={note} groups={groups} project={project} checked={checked} toggle={toggle} />
        </div>
      ))}
    </div>
  )
}, sameBlock)
