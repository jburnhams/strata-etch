// The one question: "What is waiting for my approval?" A switch names every kind with how many wait, and opens on the
// first that has any (?kind=models links to one). Pictures are decided here; the other kinds in ReviewQueue.
//
// For pictures the question is "May this picture be used?", asked of every waiting picture in turn. The picture
// is big on the left with Approve and Reject under it; everything known about it is beside it. A
// decision moves to the next picture at once: it is a useUndoable removal from the queue, so the
// request goes after the Undo window (or with the next decision), and a failed one brings the picture
// back. Nothing waits on the server, because the next few pictures are fetched before they are shown.
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import {
  apiPage,
  Button,
  DataView,
  EmptyState,
  Field,
  Input,
  KeysLegend,
  NativeSelect,
  PageHeader,
  type Shortcut,
  Skeleton,
  TextLink,
  ToggleGroup,
  UndoBar,
  useHotkeys,
  useInfiniteLoad,
  useLoad,
  useSearchParam,
  useUndoable,
  format,
} from 'strata-react'
import { api, keys, pictureUrl, type PictureSummary, type Reason, reasonWord, reasons, type ReviewKind } from '../api'
import { ReviewQueue } from './ReviewQueue'
import { Brief, CheckSection, DrawingSection, History, Others, Provenance, Regions } from './PictureDetails'

/** How many pictures past the one shown are fetched ahead. */
export const AHEAD = 3
const PAGE = 24
/** The largest the server draws (src/etch/library.py MAX_SIZE), so the big picture is sharp on a dense screen. */
const SIZE = 1024

const detailQuery = (id: number) => ({
  queryKey: keys.picture(id),
  queryFn: () => api.get('/api/pictures/{picture_id}', { path: { picture_id: id } }),
})

export function ReviewScreen() {
  const kinds = useLoad({ queryKey: keys.review, queryFn: () => api.get('/api/review') })
  return (
    <DataView
      state={kinds}
      isEmpty={found => found.length === 0}
      skeleton={
        <>
          <PageHeader title="Review" scope="Everything waiting for approval, oldest first" />
          <Skeleton className="h-10 w-full max-w-xl" />
        </>
      }
      empty={<EmptyState title="Nothing is reviewed here" />}
    >
      {found => <Chosen kinds={found} />}
    </DataView>
  )
}

function Chosen({ kinds }: { kinds: ReviewKind[] }) {
  const [asked, setKind] = useSearchParam<string>('kind', { default: '' })
  const kind = kinds.find(k => k.kind === asked) ?? kinds.find(k => k.waiting > 0) ?? kinds[0]!
  const switcher = (
    <ToggleGroup
      label="Kind"
      className="flex-wrap justify-self-start"
      value={kind.kind}
      onChange={setKind}
      options={kinds.map(k => ({ value: k.kind, label: `${k.label} (${format.integer(k.waiting)})` }))}
    />
  )
  // The page's spacing again: the panel is inside the DataView, which the layout's own gap does not reach.
  return (
    <div className="grid gap-8">
      {kind.kind === 'pictures' ? (
        <PictureReview switcher={switcher} />
      ) : (
        <ReviewQueue key={kind.kind} kind={kind.kind} waiting={kind.waiting} switcher={switcher} />
      )}
    </div>
  )
}

function PictureReview({ switcher }: { switcher: ReactNode }) {
  const queryClient = useQueryClient()
  const undoable = useUndoable()
  const [skipped, setSkipped] = useState<ReadonlySet<number>>(new Set())
  // Under keys.pictures, so a decision made on another screen refreshes the queue too.
  const queue = useInfiniteLoad({
    queryKey: [...keys.pictures, 'review'],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/pictures', {
        query: { status: 'candidate', after: cursor === undefined ? null : Number(cursor), limit: PAGE },
        signal,
      }),
    ...apiPage<PictureSummary>(),
    itemKey: p => String(p.id),
    isRemoved: undoable.isRemoved,
  })
  const facets = useLoad({ queryKey: keys.facets, queryFn: () => api.get('/api/pictures/facets') })
  const waiting = facets.status === 'ready' ? (facets.data.statuses.find(s => s.name === 'candidate')?.count ?? 0) : null

  const left = queue.status === 'ready' ? queue.data.filter(p => !skipped.has(p.id)) : []
  const current = left[0]

  // Keep the queue topped up, and fetch what is coming before it is asked for.
  const { hasMore, loadMore } = queue.more
  useEffect(() => {
    if (queue.status === 'ready' && hasMore && left.length <= AHEAD * 2) loadMore()
  }, [queue.status, hasMore, left.length, loadMore])
  const coming = left
    .slice(0, AHEAD + 1)
    .map(p => p.id)
    .join(' ')
  useEffect(() => {
    for (const id of coming.split(' ').filter(Boolean).map(Number)) {
      new Image().src = pictureUrl(id, SIZE)
      void queryClient.prefetchQuery(detailQuery(id))
      void queryClient.prefetchQuery({
        queryKey: keys.decisions(id),
        queryFn: () => api.get('/api/pictures/{picture_id}/decisions', { path: { picture_id: id } }),
      })
    }
  }, [coming, queryClient])

  // A request still inside its Undo window would be lost with the tab.
  useEffect(() => {
    if (!undoable.pending) return
    const hold = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', hold)
    return () => window.removeEventListener('beforeunload', hold)
  }, [undoable.pending])

  const [why, setWhy] = useState<{ id?: number; reason: Reason; note: string }>({ reason: '', note: '' })
  const { reason, note } = why.id === current?.id ? why : { reason: '' as Reason, note: '' }

  const decide = ({ id, name }: PictureSummary, action: 'approve' | 'reject') => {
    const body = { reason, note: note.trim() }
    undoable.schedule({
      id: String(id),
      message: `${action === 'approve' ? 'Approved' : 'Rejected'} ${name}.`,
      failure: `${name} is back in the queue: it was not ${action === 'approve' ? 'approved' : 'rejected'}.`,
      commit: async () => {
        const decided =
          action === 'approve'
            ? await api.post('/api/pictures/{picture_id}/approve', { path: { picture_id: id } })
            : await api.post('/api/pictures/{picture_id}/reject', { path: { picture_id: id }, json: body })
        queryClient.setQueryData(keys.picture(id), decided)
        // Everything that counts or lists pictures, except the queue itself, which already dropped this one.
        void queryClient.invalidateQueries({ queryKey: keys.pictures, predicate: q => q.queryKey[1] !== 'review' })
        void queryClient.invalidateQueries({ queryKey: keys.concepts })
        void queryClient.invalidateQueries({ queryKey: keys.system })
        void queryClient.invalidateQueries({ queryKey: keys.review, exact: true })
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
  // Undo stays when nothing is left to answer: the last decision can still be taken back.
  const shortcuts: Shortcut[] = [...answers, { keys: ['u'], label: 'Undo', run: undoable.undo, disabled: !undoable.pending }]
  useHotkeys(shortcuts)

  // Decisions still in their window are not on the server yet, so its count is one high for a moment.
  const still = waiting === null ? null : Math.max(0, waiting - (undoable.pending ? 1 : 0))

  return (
    <>
      <PageHeader
        title="Review"
        scope="Pictures waiting for approval, oldest first"
        finding={
          still === null ? undefined : { text: still === 0 ? 'Nothing is waiting.' : `${format.count(still, 'picture')} to decide.` }
        }
      />
      {switcher}
      <DataView
        state={queue}
        isEmpty={() => !current && !hasMore}
        skeleton={<Skeleton className="aspect-square w-full max-w-xl" />}
        empty={
          skipped.size > 0 ? (
            <EmptyState title="Only skipped pictures are left">
              <Button variant="outline" onClick={() => setSkipped(new Set())}>
                Go through them again
              </Button>
            </EmptyState>
          ) : (
            <EmptyState title="All decided">New drawings will appear here when they arrive.</EmptyState>
          )
        }
      >
        {() =>
          current ? (
            <div className="grid items-start gap-8 lg:grid-cols-5">
              <div className="grid gap-4 lg:sticky lg:top-4 lg:col-span-3">
                <img
                  key={current.id}
                  src={pictureUrl(current.id, SIZE)}
                  alt={current.name}
                  width={SIZE}
                  height={SIZE}
                  className="aspect-square h-auto w-full max-w-xl rounded-surface border border-border bg-card object-contain p-6"
                />
                {/* The bar holds one message: while it offers Undo for the last decision, an earlier failure is said here. */}
                {undoable.pending && undoable.failed && (
                  <p role="alert" className="type-body-sm text-danger">
                    {undoable.failed.removal.failure} {undoable.failed.message}
                  </p>
                )}
                <div className="flex max-w-xl flex-wrap justify-center gap-3">
                  <Button variant="default" onClick={() => decide(current, 'approve')}>
                    Approve
                  </Button>
                  <Button variant="outline" onClick={() => decide(current, 'reject')}>
                    Reject
                  </Button>
                </div>
                <KeysLegend shortcuts={shortcuts} />
              </div>
              <Sidebar
                key={current.id}
                summary={current}
                reason={reason}
                note={note}
                onWhy={(next: { reason: Reason; note: string }) => setWhy({ id: current.id, ...next })}
              />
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

type SidebarProps = {
  summary: PictureSummary
  reason: Reason
  note: string
  onWhy: (next: { reason: Reason; note: string }) => void
}

function Sidebar({ summary, reason, note, onWhy }: SidebarProps) {
  const load = useLoad(detailQuery(summary.id))
  return (
    <aside aria-label="Details" className="grid min-w-0 gap-6 lg:col-span-2">
      <div className="grid gap-1">
        <h2 className="type-heading">{summary.name}</h2>
        <TextLink to={`/pictures/${summary.id}`}>Picture #{summary.id}</TextLink>
      </div>
      {load.status === 'loading' && <Skeleton className="h-64 w-full" />}
      {load.status === 'ready' && (
        <div className="grid min-w-0 break-words">
          <Brief p={load.data} />
        </div>
      )}
      <div className="grid gap-3">
        <Field label="Reason, if rejecting">
          <NativeSelect value={reason} onChange={event => onWhy({ reason: event.target.value as Reason, note })}>
            {reasons.map(r => (
              <option key={r} value={r}>
                {reasonWord(r)}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="In your own words (optional)">
          <Input value={note} maxLength={500} autoComplete="off" onChange={event => onWhy({ reason, note: event.target.value })} />
        </Field>
      </div>
      <DataView
        state={load}
        isEmpty={() => false}
        skeleton={<Skeleton className="h-64 w-full" />}
        empty={<EmptyState title="No such picture">The library has no picture with that number.</EmptyState>}
      >
        {p => (
          <div className="grid min-w-0 gap-6 break-words">
            <Provenance p={p} />
            {p.drawing && <DrawingSection d={p.drawing} />}
            <CheckSection id={p.id} />
            <Others p={p} />
            <Regions p={p} />
            <History id={p.id} />
          </div>
        )}
      </DataView>
    </aside>
  )
}
