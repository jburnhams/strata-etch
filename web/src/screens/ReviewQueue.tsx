// The one question: "May this be used?", asked of everything of one kind that waits for it: moving parts, animations,
// models and sounds (pictures have their own panel, ReviewScreen, with the brief and the check beside them). The server
// says how each is shown (a picture, a model or a sound), so a new kind needs nothing here.
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import {
  apiPage,
  Button,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  KeysLegend,
  MediaPlayer,
  NativeSelect,
  PageHeader,
  type Shortcut,
  Skeleton,
  TextLink,
  UndoBar,
  useHotkeys,
  useInfiniteLoad,
  useUndoable,
} from 'strata-react'
import { api, keys, type Reason, reasonWord, reasons, type ReviewItem } from '../api'
import { LookChoice, useLookChoice } from './LookChoice'
import { MaterialLook } from './MaterialLook'
import { ModelLook } from './ModelLook'

const PAGE = 24
const AHEAD = 3

export function ReviewQueue({ kind, waiting, switcher }: { kind: string; waiting: number; switcher: ReactNode }) {
  const queryClient = useQueryClient()
  const undoable = useUndoable()
  const [skipped, setSkipped] = useState<ReadonlySet<number>>(new Set())
  const queue = useInfiniteLoad({
    queryKey: [...keys.review, kind],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/review/{kind}', {
        path: { kind },
        query: { after: cursor === undefined ? null : Number(cursor), limit: PAGE },
        signal,
      }),
    ...apiPage<ReviewItem>(),
    itemKey: i => String(i.id),
    isRemoved: undoable.isRemoved,
  })

  const left = queue.status === 'ready' ? queue.data.filter(i => !skipped.has(i.id)) : []
  const current = left[0]
  const { hasMore, loadMore } = queue.more
  useEffect(() => {
    if (queue.status === 'ready' && hasMore && left.length <= AHEAD * 2) loadMore()
  }, [queue.status, hasMore, left.length, loadMore])

  // A request still inside its Undo window would be lost with the tab.
  useEffect(() => {
    if (!undoable.pending) return
    const hold = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', hold)
    return () => window.removeEventListener('beforeunload', hold)
  }, [undoable.pending])

  const [why, setWhy] = useState<{ id?: number; reason: Reason; note: string }>({ reason: '', note: '' })
  const { reason, note } = why.id === current?.id ? why : { reason: '' as Reason, note: '' }

  const decide = (item: ReviewItem, action: 'approve' | 'reject') => {
    const body = { action, reason: action === 'reject' ? reason : ('' as Reason), note: note.trim() }
    undoable.schedule({
      id: String(item.id),
      message: `${action === 'approve' ? 'Approved' : 'Rejected'} ${item.title}.`,
      failure: `${item.title} is back in the queue: it was not ${action === 'approve' ? 'approved' : 'rejected'}.`,
      commit: async () => {
        await api.post('/api/review/{kind}/{item_id}', { path: { kind, item_id: item.id }, json: body })
        // Every count and list of what was decided, except this queue, which already dropped it.
        void queryClient.invalidateQueries({ predicate: q => !(q.queryKey[0] === keys.review[0] && q.queryKey[1] === kind) })
      },
    })
  }

  const answers: Shortcut[] = current
    ? [
        { keys: ['a'], label: 'Approve', run: () => decide(current, 'approve') },
        { keys: ['r'], label: 'Reject', run: () => decide(current, 'reject') },
        { keys: ['s'], label: 'Skip for now', run: () => setSkipped(new Set(skipped).add(current.id)) },
      ]
    : []
  const shortcuts: Shortcut[] = [...answers, { keys: ['u'], label: 'Undo', run: undoable.undo, disabled: !undoable.pending }]
  useHotkeys(shortcuts)

  const still = Math.max(0, waiting - (undoable.pending ? 1 : 0))

  return (
    <>
      <PageHeader
        title="Review"
        scope="Everything waiting for approval, oldest first"
        finding={{ text: still === 0 ? 'Nothing is waiting.' : `${format.integer(still)} of this kind to decide.` }}
      />
      {switcher}
      <DataView
        state={queue}
        isEmpty={() => !current && !hasMore}
        skeleton={<Skeleton className="aspect-square w-full max-w-xl" />}
        empty={
          skipped.size > 0 ? (
            <EmptyState title="Only skipped ones are left">
              <Button variant="outline" onClick={() => setSkipped(new Set())}>
                Go through them again
              </Button>
            </EmptyState>
          ) : (
            <EmptyState title="All decided">New work of this kind will appear here when it arrives.</EmptyState>
          )
        }
      >
        {() =>
          current ? (
            <div className="grid max-w-xl gap-4">
              <div className="grid gap-1">
                <h2 className="type-heading">{current.title}</h2>
                <p className="type-body-sm text-muted-foreground break-words">{current.detail}</p>
                <TextLink to={current.link}>Everything about it</TextLink>
              </div>
              <Shown key={current.id} item={current} />
              {undoable.pending && undoable.failed && (
                <p role="alert" className="type-body-sm text-danger">
                  {undoable.failed.removal.failure} {undoable.failed.message}
                </p>
              )}
              <div className="flex flex-wrap justify-center gap-3">
                <Button variant="default" onClick={() => decide(current, 'approve')}>
                  Approve
                </Button>
                <Button variant="outline" onClick={() => decide(current, 'reject')}>
                  Reject
                </Button>
              </div>
              <KeysLegend shortcuts={shortcuts} />
              {kind === 'sounds' && (
                <Field label="Reason, if rejecting">
                  <NativeSelect value={reason} onChange={e => setWhy({ id: current.id, note, reason: e.target.value as Reason })}>
                    {reasons.map(r => (
                      <option key={r} value={r}>
                        {reasonWord(r)}
                      </option>
                    ))}
                  </NativeSelect>
                </Field>
              )}
              <Field label="In your own words (optional)">
                <Input
                  value={note}
                  maxLength={500}
                  autoComplete="off"
                  onChange={e => setWhy({ id: current.id, reason, note: e.target.value })}
                />
              </Field>
            </div>
          ) : (
            <Skeleton className="aspect-square w-full max-w-xl" />
          )
        }
      </DataView>
      <UndoBar undoable={undoable} />
    </>
  )
}

const frame = 'aspect-square h-auto w-full rounded-surface border border-border bg-white object-contain p-6'

function Shown({ item }: { item: ReviewItem }) {
  if (item.preview === 'audio')
    return <MediaPlayer kind="audio" controls="strata" shortcuts={false} src={api.url(item.src)} label={item.title} />
  // A model's item is numbered as its model is.
  if (item.preview === 'model') return <ShownModel item={item} />
  if (item.preview === 'material') return <ShownMaterial item={item} />
  return <img src={api.url(item.src)} alt={item.title} className={frame} />
}

/** The model to turn round, in any look, as its own page shows it. */
function ShownModel({ item }: { item: ReviewItem }) {
  const choice = useLookChoice(item.id)
  return (
    <div className="grid gap-3">
      <LookChoice choice={choice} />
      <ModelLook id={item.id} {...choice.viewer} label={item.title} />
    </div>
  )
}

/** The material's textured sample block to turn round, in any look, as its own page shows it. */
function ShownMaterial({ item }: { item: ReviewItem }) {
  const choice = useLookChoice(item.id)
  return (
    <div className="grid gap-3">
      <LookChoice choice={choice} />
      <MaterialLook id={item.id} look={choice.drawn?.name ?? choice.plain} label={item.title} />
    </div>
  )
}
