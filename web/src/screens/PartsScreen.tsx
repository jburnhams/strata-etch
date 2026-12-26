// The one question: "Do the right parts move, about the right points?" The drawing with every part moving, a pin on each
// pivot to drag (or nudge with the arrow keys), each part's way of moving, and the approval of the set as it stands. A
// change is saved as a new set, so what was proposed stays as it was.
import { useQueryClient } from '@tanstack/react-query'
import { type KeyboardEvent, type PointerEvent, useState } from 'react'
import { useParams } from 'react-router'
import { AsyncButton, ButtonLink, DataView, EmptyState, NativeSelect, PageHeader, Skeleton, useAsyncAction, useLoad } from 'strata-react'
import { api, keys, pictureUrl, statusWord } from '../api'
import type { Schema } from '../api.generated'

type TagsOut = Schema<'TagsOut'>
type Part = Schema<'etch__tags__Part-Output'>
type Point = [number, number]

const movesWords: Record<Part['moves'], string> = {
  body: 'The body',
  attached: 'Goes with its parent',
  still: 'Fixed to the stage',
  wheel: 'Wheel',
  hinge: 'Hinge',
  slider: 'Slider',
  chain: 'Chain',
  soft: 'Soft',
}
const turnWords: Record<NonNullable<Part['turn']>, string> = {
  clockwise: 'Clockwise',
  anticlockwise: 'Anticlockwise',
  either: 'Either way',
}
const pivoted: readonly Part['moves'][] = ['wheel', 'hinge', 'soft', 'chain']

/** A part moving `moves` way, with what that way needs: a pivot in the middle, or a short slide, to be dragged into place. */
export function moving(part: Part, moves: Part['moves'], box: number[]): Part {
  const [x = 0, y = 0, width = 100, height = 100] = box
  return {
    ...part,
    moves,
    pivot: pivoted.includes(moves) ? (part.pivot ?? [x + width / 2, y + height / 2]) : null,
    travel: moves === 'slider' ? (part.travel ?? [width / 10, 0]) : null,
  }
}

export function PartsScreen() {
  const id = Number(useParams().id)
  const load = useLoad({
    queryKey: [...keys.picture(id), 'tags'],
    queryFn: async () => {
      const [elements, tags] = await Promise.all([
        api.get('/api/pictures/{picture_id}/elements', { path: { picture_id: id } }),
        api.get('/api/tags', { query: { picture_id: id } }),
      ])
      return { box: elements.view_box.split(/[\s,]+/).map(Number), tags: tags[0] ?? null }
    },
  })
  return (
    <div className="grid gap-6">
      <PageHeader title="Moving parts" actions={<ButtonLink to={`/pictures/${id}`}>Back to the picture</ButtonLink>} />
      <DataView
        state={load}
        isEmpty={d => d.tags === null}
        skeleton={<Skeleton className="size-96" />}
        empty={<EmptyState title="Not tagged yet">Nothing has said which parts of this picture move.</EmptyState>}
      >
        {d => d.tags && <Editor key={d.tags.id} id={id} box={d.box} saved={d.tags} />}
      </DataView>
    </div>
  )
}

function Editor({ id, box, saved }: { id: number; box: number[]; saved: TagsOut }) {
  const queryClient = useQueryClient()
  const [parts, setParts] = useState(saved.tags.parts)
  const [held, setHeld] = useState<string | null>(null)
  const changed = JSON.stringify(parts) !== JSON.stringify(saved.tags.parts)
  const [x0 = 0, y0 = 0, width = 100, height = 100] = box
  const reload = () => queryClient.invalidateQueries({ queryKey: [...keys.picture(id), 'tags'] })
  const save = useAsyncAction(async () => {
    await api.post('/api/pictures/{picture_id}/tags', { path: { picture_id: id }, json: { tags: { parts }, source: 'person' } })
    await reload()
  })
  const approve = useAsyncAction(async () => {
    await api.post('/api/tags/{tags_id}/approve', { path: { tags_id: saved.id } })
    await reload()
  })
  const reject = useAsyncAction(async () => {
    await api.post('/api/tags/{tags_id}/reject', { path: { tags_id: saved.id } })
    await reload()
  })

  const change = (name: string, to: (part: Part) => Part) => setParts(all => all.map(p => (p.name === name ? to(p) : p)))
  const place = (name: string, [x, y]: Point) =>
    change(name, p => ({
      ...p,
      pivot: [Math.round(Math.min(Math.max(x, x0), x0 + width) * 10) / 10, Math.round(Math.min(Math.max(y, y0), y0 + height) * 10) / 10],
    }))
  const drag = (name: string) => (e: PointerEvent<SVGCircleElement>) => {
    const frame = e.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (held !== name || !frame?.width) return
    place(name, [x0 + ((e.clientX - frame.left) / frame.width) * width, y0 + ((e.clientY - frame.top) / frame.height) * height])
  }
  const nudge = (part: Part) => (e: KeyboardEvent) => {
    const step = (e.shiftKey ? 10 : 1) * (width / 200)
    const by: Record<string, Point> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
    const to = by[e.key]
    if (!to || !part.pivot) return
    e.preventDefault()
    place(part.name, [part.pivot[0] + to[0], part.pivot[1] + to[1]])
  }

  return (
    <div className="grid items-start gap-6 md:grid-cols-2">
      <div className="grid gap-2">
        <div className="relative rounded-surface border border-border bg-white">
          <img
            className="block w-full"
            style={{ aspectRatio: width / height }}
            src={changed ? pictureUrl(id, 512) : api.url(`/api/tags/${saved.id}/svg`)}
            alt={changed ? 'The drawing, still' : 'The drawing, with its parts moving'}
          />
          <svg className="absolute inset-0 size-full touch-none" viewBox={box.join(' ')}>
            {parts.map(part =>
              pivoted.includes(part.moves) && part.pivot ? (
                <circle
                  key={part.name}
                  role="button"
                  tabIndex={0}
                  aria-label={`Pivot of ${part.name}, at ${part.pivot[0]}, ${part.pivot[1]}`}
                  cx={part.pivot[0]}
                  cy={part.pivot[1]}
                  r={width / 45}
                  strokeWidth={width / 180}
                  className="cursor-grab fill-primary stroke-background"
                  onPointerDown={e => {
                    e.currentTarget.setPointerCapture?.(e.pointerId)
                    setHeld(part.name)
                  }}
                  onPointerMove={drag(part.name)}
                  onPointerUp={() => setHeld(null)}
                  onKeyDown={nudge(part)}
                >
                  <title>{part.name}</title>
                </circle>
              ) : null,
            )}
          </svg>
        </div>
        <p className="type-body-sm text-muted-foreground">
          {changed ? 'Save to see the parts move as changed.' : 'Drag a dot to where the part turns, or focus it and use the arrow keys.'}
        </p>
      </div>
      <div className="grid gap-4">
        <p role="status" className="type-body-sm">
          {statusWord(saved.status)}, proposed by {saved.source}.
        </p>
        <ul className="grid gap-3">
          {parts.map(part => (
            <li key={part.name} className="flex flex-wrap items-center justify-between gap-2">
              <span className="type-label">
                {part.name}
                {part.parent ? <span className="text-muted-foreground"> on {part.parent}</span> : null}
              </span>
              {part.moves === 'wheel' && (
                <NativeSelect
                  aria-label={`Which way ${part.name} turns`}
                  value={part.turn ?? 'either'}
                  onChange={e => change(part.name, p => ({ ...p, turn: e.target.value as Part['turn'] }))}
                >
                  {Object.entries(turnWords).map(([turn, word]) => (
                    <option key={turn} value={turn}>
                      {word}
                    </option>
                  ))}
                </NativeSelect>
              )}
              {part.parent ? (
                <NativeSelect
                  aria-label={`How ${part.name} moves`}
                  value={part.moves}
                  onChange={e => change(part.name, p => moving(p, e.target.value as Part['moves'], box))}
                >
                  {Object.entries(movesWords)
                    .filter(([moves]) => moves !== 'body')
                    .map(([moves, word]) => (
                      <option key={moves} value={moves}>
                        {word}
                      </option>
                    ))}
                </NativeSelect>
              ) : (
                <span className="type-body-sm">{movesWords[part.moves]}</span>
              )}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-2">
          <AsyncButton
            variant="outline"
            disabled={!changed}
            phase={save.phase}
            error={save.error}
            labels={{ idle: 'Save changes', pending: 'Saving…', done: 'Saved' }}
            onClick={() => void save.run()}
          />
          <AsyncButton
            variant="default"
            disabled={changed || saved.status === 'approved'}
            phase={approve.phase}
            error={approve.error}
            labels={{ idle: 'Approve', pending: 'Approving…', done: 'Approved' }}
            onClick={() => void approve.run()}
          />
          <AsyncButton
            variant="outline"
            disabled={changed || saved.status === 'rejected'}
            phase={reject.phase}
            error={reject.error}
            labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
            onClick={() => void reject.run()}
          />
        </div>
      </div>
    </div>
  )
}
