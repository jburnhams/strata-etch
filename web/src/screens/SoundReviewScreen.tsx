// The one question: "May this waiting sound take be used?" Works through candidate sounds oldest
// first with MediaPlayer, undoable Approve/Reject decisions and keyboard shortcuts (a, r, s, u).
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import {
  apiPage,
  Button,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  KeysLegend,
  MediaPlayer,
  NativeSelect,
  PageHeader,
  PropertyList,
  type Shortcut,
  Skeleton,
  TextLink,
  UndoBar,
  useHotkeys,
  useInfiniteLoad,
  useLoad,
  useUndoable,
} from 'strata-react'
import { api, orMissing, type Reason, reasonWord, reasons } from '../api'
import { assetLink, familyWord, formatDuration, soundKeys, soundStatusWords, type SoundSummary, soundWavUrl } from '../sounds'

const PAGE = 24
const AHEAD = 3

export function SoundReviewScreen() {
  const queryClient = useQueryClient()
  const undoable = useUndoable()
  const [skipped, setSkipped] = useState<ReadonlySet<number>>(new Set())
  const queue = useInfiniteLoad({
    queryKey: [...soundKeys.sounds, 'review'],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/sounds', {
        query: { status: 'candidate', after: cursor === undefined ? null : Number(cursor), limit: PAGE },
        signal,
      }),
    ...apiPage<SoundSummary>(),
    itemKey: s => String(s.id),
    isRemoved: undoable.isRemoved,
  })
  const facets = useLoad({ queryKey: soundKeys.facets, queryFn: () => api.get('/api/sounds/facets') })
  const waiting = facets.status === 'ready' ? (facets.data.statuses.find(s => s.name === 'candidate')?.count ?? 0) : null

  const left = queue.status === 'ready' ? queue.data.filter(s => !skipped.has(s.id)) : []
  const current = left[0]
  const { hasMore, loadMore } = queue.more

  useEffect(() => {
    if (queue.status === 'ready' && hasMore && left.length <= AHEAD * 2) loadMore()
  }, [queue.status, hasMore, left.length, loadMore])

  useEffect(() => {
    if (!undoable.pending) return
    const hold = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', hold)
    return () => window.removeEventListener('beforeunload', hold)
  }, [undoable.pending])

  const [why, setWhy] = useState<{ id?: number; reason: Reason; note: string }>({ reason: '', note: '' })
  const { reason, note } = why.id === current?.id ? why : { reason: '' as Reason, note: '' }

  const decide = (s: SoundSummary, action: 'approve' | 'reject') => {
    const body = { reason, note: note.trim() }
    undoable.schedule({
      id: String(s.id),
      message: `${action === 'approve' ? 'Approved' : 'Rejected'} ${s.name} — ${s.action}.`,
      failure: `${s.name} — ${s.action} is back in the queue: it was not ${action === 'approve' ? 'approved' : 'rejected'}.`,
      commit: async () => {
        const updated =
          action === 'approve'
            ? await api.post('/api/sounds/{sound_id}/approve', { path: { sound_id: s.id }, json: { note: '' } })
            : await api.post('/api/sounds/{sound_id}/reject', { path: { sound_id: s.id }, json: body })
        queryClient.setQueryData(soundKeys.sound(s.id), updated)
        void queryClient.invalidateQueries({ queryKey: soundKeys.sounds, predicate: q => q.queryKey[1] !== 'review' })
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

  const still = waiting === null ? null : Math.max(0, waiting - (undoable.pending ? 1 : 0))

  return (
    <>
      <PageHeader
        title="Review sounds"
        scope="Sounds waiting for approval, oldest first"
        finding={still === null ? undefined : { text: still === 0 ? 'Nothing is waiting.' : `${format.count(still, 'sound')} to decide.` }}
        actions={
          <ButtonLink to="/sounds" variant="outline">
            All sounds
          </ButtonLink>
        }
      />
      <DataView
        state={queue}
        isEmpty={() => !current && !hasMore}
        skeleton={<Skeleton className="h-40 w-full max-w-xl" />}
        empty={
          skipped.size > 0 ? (
            <EmptyState title="Only skipped sounds are left">
              <Button variant="outline" onClick={() => setSkipped(new Set())}>
                Go through them again
              </Button>
            </EmptyState>
          ) : (
            <EmptyState title="All decided">New sound takes will appear here when they arrive.</EmptyState>
          )
        }
      >
        {() =>
          current ? (
            <div className="grid items-start gap-8 lg:grid-cols-5">
              <div className="grid gap-4 lg:col-span-3">
                <div className="grid gap-2">
                  <h2 className="type-heading">
                    {current.name} — {current.action}
                  </h2>
                  <p className="type-body-sm text-muted-foreground">
                    {familyWord(current.family)} · {formatDuration(current.duration_s)} · {current.origin}
                  </p>
                </div>
                <MediaPlayer
                  key={current.id}
                  kind="audio"
                  controls="strata"
                  shortcuts={false}
                  src={soundWavUrl(current.id)}
                  label={`${current.name} ${current.action}`}
                  className="max-w-xl"
                />
                {undoable.pending && undoable.failed && (
                  <p role="alert" className="type-body-sm text-danger">
                    {undoable.failed.removal.failure} {undoable.failed.message}
                  </p>
                )}
                <div className="flex max-w-xl flex-wrap gap-3">
                  <Button variant="default" onClick={() => decide(current, 'approve')}>
                    Approve
                  </Button>
                  <Button variant="outline" onClick={() => decide(current, 'reject')}>
                    Reject
                  </Button>
                </div>
                <KeysLegend shortcuts={shortcuts} />
              </div>
              <SoundReviewSidebar
                key={current.id}
                summary={current}
                reason={reason}
                note={note}
                onWhy={(next: { reason: Reason; note: string }) => setWhy({ id: current.id, ...next })}
              />
            </div>
          ) : (
            <Skeleton className="h-40 w-full max-w-xl" />
          )
        }
      </DataView>
      <UndoBar undoable={undoable} />
    </>
  )
}

function SoundReviewSidebar({
  summary,
  reason,
  note,
  onWhy,
}: {
  summary: SoundSummary
  reason: Reason
  note: string
  onWhy: (next: { reason: Reason; note: string }) => void
}) {
  const detail = useLoad({
    queryKey: soundKeys.sound(summary.id),
    queryFn: () => api.get('/api/sounds/{sound_id}', { path: { sound_id: summary.id } }),
  })
  const asset = assetLink(summary)
  return (
    <aside aria-label="Details" className="grid min-w-0 gap-6 lg:col-span-2">
      <TextLink to={`/sounds/${summary.id}`}>Sound #{summary.id}</TextLink>
      <div className="grid gap-3">
        <Field label="Reason, if rejecting">
          <NativeSelect value={reason} onChange={e => onWhy({ reason: e.target.value as Reason, note })}>
            {reasons.map(r => (
              <option key={r} value={r}>
                {reasonWord(r)}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="In your own words (optional)">
          <Input value={note} maxLength={500} autoComplete="off" onChange={e => onWhy({ reason, note: e.target.value })} />
        </Field>
      </div>
      <PropertyList
        label="About this sound"
        items={[
          { term: 'Linked asset', value: asset ? <TextLink to={asset.to}>{asset.label}</TextLink> : null },
          { term: 'Animation clip', value: orMissing(summary.clip) },
          { term: 'Tags', value: orMissing(summary.tags.join(', ')) },
          { term: 'Source', value: summary.source },
          { term: 'Licence', value: summary.licence },
        ]}
      />
      {detail.status === 'ready' && detail.data.others.length > 0 && (
        <section aria-labelledby="review-others" className="grid gap-2">
          <h3 id="review-others" className="type-label">
            Other takes
          </h3>
          <ul className="grid gap-1 type-body-sm">
            {detail.data.others.map(other => (
              <li key={other.id}>
                <TextLink to={`/sounds/${other.id}`}>Take #{other.id}</TextLink> ({soundStatusWords[other.status]})
              </li>
            ))}
          </ul>
        </section>
      )}
    </aside>
  )
}
