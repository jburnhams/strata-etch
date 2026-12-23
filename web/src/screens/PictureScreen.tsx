// The one question: "Is this the picture we want, and may it be used?" Show the SVG,
// its structured brief and where it came from, then the immutable evidence of the decision.
// Every read is a DataView: loading, failed, empty and candidate states are all intentional.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useRef, useState } from 'react'
import { useParams } from 'react-router'
import {
  AsyncButton,
  type AsyncAction,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  NativeSelect,
  PageHeader,
  type Phase,
  PropertyList,
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import {
  api,
  keys,
  orMissing,
  pictureUrl,
  type CheckOut,
  type DecisionOut,
  type PictureDetail,
  type Reason,
  reasonWord,
  reasons,
  statusWord,
} from '../api'

export function describePicture(p: PictureDetail): string {
  if (p.decided) return `${statusWord(p.status)} on ${format.dateTime(p.decided)}.`
  return `${statusWord(p.status)}: imported with the library, no decision made here yet.`
}

function describeRegion(region: NonNullable<PictureDetail['regions']>[number]): string {
  if (region.shape === 'rect') return `rect ${region.x0},${region.y0} to ${region.x1},${region.y1}`
  if (region.shape === 'circle') return `circle at ${region.x},${region.y}, radius ${region.r}`
  if (region.points) return `${region.points.length} polygon points`
  return 'polygon (points not supplied)'
}

export function PictureScreen() {
  const id = Number(useParams().id)
  const [revision, setRevision] = useState<PictureDetail | null>(null)
  const load = useLoad({ queryKey: keys.picture(id), queryFn: () => api.get('/api/pictures/{picture_id}', { path: { picture_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<PictureSkeleton />}
      empty={<EmptyState title="No such picture">The library has no picture with that number.</EmptyState>}
    >
      {p => <PictureView key={p.id} p={revision?.id === p.id ? revision : p} onAccepted={setRevision} />}
    </DataView>
  )
}

function PictureSkeleton() {
  return (
    <div className="grid gap-6" aria-hidden>
      <Skeleton className="h-8 w-48" />
      <Skeleton className="size-64" />
      <Skeleton className="h-(--control-h) w-32" />
    </div>
  )
}

type ReviewRequest = { action: 'approve' | 'unapprove' | 'reopen'; note?: never } | { action: 'reject'; note: string; reason: Reason }
type ReviewAction = ReviewRequest['action']

function usePictureReview(id: number, onAccepted: (picture: PictureDetail) => void) {
  const queryClient = useQueryClient()
  const request = useRef<ReviewRequest | null>(null)
  const action = useAsyncAction(async () => {
    // Start supplies the request immediately before invoking Strata's no-argument runner.
    const pendingRequest = request.current as ReviewRequest
    const accepted =
      pendingRequest.action === 'reject'
        ? await api.post('/api/pictures/{picture_id}/reject', {
            path: { picture_id: id },
            json: { note: pendingRequest.note, reason: pendingRequest.reason },
          })
        : pendingRequest.action === 'approve'
          ? await api.post('/api/pictures/{picture_id}/approve', { path: { picture_id: id } })
          : await api.post('/api/pictures/{picture_id}/unapprove', { path: { picture_id: id } })
    // A 200 response is authoritative even if a subsequent refetch fails. Write it to the useLoad query and let that
    // load disclose its own stale error: it must not become an "Unable to review" mutation failure.
    queryClient.setQueryData(keys.picture(id), accepted)
    onAccepted(accepted)
    // The picture collection key already includes its detail and history children. Invalidating only the two roots
    // avoids starting a second refetch of the same history query before the first finishes. Read failures remain
    // ordinary stale-load errors, not a rejected mutation; the accepted version above stays authoritative meanwhile.
    void Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.pictures }),
      queryClient.invalidateQueries({ queryKey: keys.concepts }),
      queryClient.invalidateQueries({ queryKey: keys.system }),
    ])
  })
  return {
    ...action,
    start: (next: ReviewRequest) => {
      request.current = next
      void action.run()
    },
  }
}

function PictureView({ p, onAccepted }: { p: PictureDetail; onAccepted: (picture: PictureDetail) => void }) {
  const approved = p.status === 'approved'
  const intent = useRef(p.status)
  const [active, setActive] = useState<{ id: number; action: ReviewAction } | null>(null)
  const [showReject, setShowReject] = useState(false)
  const canApprove = p.status !== 'rejected'
  const review = usePictureReview(p.id, accepted => {
    onAccepted(accepted)
    if (accepted.status !== 'candidate') setShowReject(false)
  })
  const operation = active?.id === p.id ? active.action : null
  const pending = review.phase === 'pending'
  const phase = operation && operation !== 'reject' ? review.phase : 'idle'
  const intentOperation = review.phase === 'done' && operation !== 'reject' ? intent.current : p.status
  const labels =
    intentOperation === 'approved'
      ? { idle: 'Unapprove', pending: 'Unapproving…', done: 'Unapproved' }
      : intentOperation === 'rejected'
        ? { idle: 'Reopen for review', pending: 'Reopening…', done: 'Reopened' }
        : intentOperation === 'superseded'
          ? { idle: 'Restore this version', pending: 'Restoring…', done: 'Restored' }
          : { idle: 'Approve', pending: 'Approving…', done: 'Approved' }

  // Key the requested action to the picture so navigation cannot turn a pending review into a different revision.
  return (
    <>
      <PageHeader
        title={p.name}
        scope={`${statusWord(p.status)} · ${p.look_title}`}
        finding={{ text: describePicture(p) }}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {(canApprove || p.status === 'rejected') && (
              <AsyncButton
                variant={approved ? 'outline' : 'default'}
                phase={phase}
                error={phase === 'error' ? review.error : undefined}
                disabled={pending}
                onClick={() => {
                  const requested: ReviewAction = approved ? 'unapprove' : p.status === 'rejected' ? 'reopen' : 'approve'
                  intent.current = p.status
                  setActive({ id: p.id, action: requested })
                  review.start({ action: requested })
                }}
                labels={labels}
              />
            )}
            {p.status === 'candidate' && !showReject && (
              <AsyncButton
                variant="outline"
                phase="idle"
                labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
                disabled={pending}
                onClick={() => setShowReject(true)}
              />
            )}
          </div>
        }
      />
      {review.phase === 'error' && operation !== 'reject' && (
        <p className="type-body-sm text-danger">
          {review.error} {operation === 'reopen' ? 'The picture was not reopened.' : 'The decision was not saved.'}
        </p>
      )}
      <img
        src={pictureUrl(p.id, 512)}
        alt={p.name}
        width={256}
        height={256}
        className="size-64 rounded-surface border border-border bg-card object-contain p-4"
      />
      <PropertyList
        label="Where it came from"
        items={[
          { term: 'Look', value: p.look_title },
          { term: 'Licence', value: p.licence },
          { term: 'Attribution', value: orMissing(p.attribution) },
          { term: 'Origin', value: p.origin },
          { term: 'Source', value: p.source_ref },
          { term: 'Category', value: orMissing(p.category) },
          { term: 'Also called', value: orMissing(p.plural) },
          { term: 'Goes with', value: orMissing(p.tags.join(', ')) },
          { term: 'Tags', value: orMissing(p.picture_tags.join(', ')) },
          { term: 'Added', value: format.dateTime(p.created) },
          { term: 'SVG SHA-256', value: p.svg_sha256 },
        ]}
      />
      {p.drawing && <DrawingSection d={p.drawing} />}
      {p.status === 'candidate' && <CheckSection id={p.id} />}
      {p.others.length > 0 && (
        <section aria-labelledby="others" className="grid gap-2">
          <h2 id="others" className="type-heading">
            Already approved for this concept
          </h2>
          <ul className="flex flex-wrap gap-4">
            {p.others.map(other => (
              <li key={other.id} className="grid justify-items-center gap-1">
                <img
                  src={pictureUrl(other.id, 256)}
                  alt={`${p.name} in ${other.look}`}
                  width={128}
                  height={128}
                  className="size-32 rounded-surface border border-border bg-card object-contain p-2"
                />
                <a href={`${other.id}`} className="type-body-sm">
                  #{other.id}, {other.look}
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
      {p.status === 'candidate' && showReject && (
        <RejectForm
          review={review}
          phase={operation === 'reject' ? review.phase : 'idle'}
          disabled={pending}
          onReject={(note, reason) => {
            setActive({ id: p.id, action: 'reject' })
            review.start({ action: 'reject', note, reason })
          }}
          onCancel={() => setShowReject(false)}
        />
      )}
      <section aria-labelledby="structured-brief" className="grid gap-2">
        <h2 id="structured-brief" className="type-heading">
          Structured brief
        </h2>
        {p.spec ? (
          <PropertyList
            label="Specification"
            items={[
              { term: 'Spec version', value: p.spec_version },
              { term: 'Kind', value: p.spec.kind },
              { term: 'Description', value: orMissing(p.spec.alt) },
              { term: 'Labels', value: orMissing(p.spec.labels.join(', ')) },
              { term: 'Relations', value: orMissing(p.spec.relations.join(', ')) },
              { term: 'Forbidden', value: orMissing(p.spec.forbidden.join(', ')) },
              { term: 'Elements', value: JSON.stringify(p.spec.elements) },
              { term: 'Canvas', value: JSON.stringify(p.spec.canvas) },
            ]}
          />
        ) : (
          <p className="type-body-sm text-muted">
            This picture has no immutable structured brief attached. Ordinary imported icons do not need one.
          </p>
        )}
      </section>
      <section aria-labelledby="regions" className="grid gap-2">
        <h2 id="regions" className="type-heading">
          Hit regions
        </h2>
        {p.regions?.length ? (
          <ul className="grid gap-1">
            {p.regions.map(region => (
              <li key={region.id}>
                {region.label}: {describeRegion(region)}
              </li>
            ))}
          </ul>
        ) : (
          <p className="type-body-sm text-muted">No interactive hit regions. Ordinary imported illustrations do not need them.</p>
        )}
      </section>
      <History id={p.id} />
      <div className="flex flex-wrap gap-3">
        <ButtonLink to={`/concepts/${p.concept_id}`} variant="outline">
          All pictures of {p.name}
        </ButtonLink>
        <ButtonLink to="/" variant="outline">
          Back to the library
        </ButtonLink>
      </div>
    </>
  )
}

function DrawingSection({ d }: { d: NonNullable<PictureDetail['drawing']> }) {
  return (
    <section aria-labelledby="drawing" className="grid gap-2">
      <h2 id="drawing" className="type-heading">
        How it was drawn
      </h2>
      <PropertyList
        label="How it was drawn"
        items={[
          { term: 'Drawing job', value: `#${d.job_id}` },
          { term: 'Drawn by', value: d.author_model },
          { term: 'Judged by', value: d.judge_model },
          { term: 'Cost', value: `$${d.cost_usd.toFixed(4)}` },
          {
            term: 'Agent run',
            value: d.agent_run_url ? (
              <a href={d.agent_run_url} target="_blank" rel="noreferrer">
                Run {d.agent_run_id} in strata-agent
              </a>
            ) : (
              orMissing(d.agent_run_id === null ? '' : `Run ${d.agent_run_id}`)
            ),
          },
        ]}
      />
    </section>
  )
}

const verdictWords: Record<string, string> = {
  matches: 'Matches the concept',
  'looks-like-other': 'Looks more like something else',
  unclear: 'Unclear',
}

function CheckSection({ id }: { id: number }) {
  const load = useLoad({
    queryKey: keys.check(id),
    // A picture nobody has checked yet has no kept check (the server says 404): that is "no check", not a failure.
    queryFn: () =>
      api
        .get('/api/pictures/{picture_id}/check', { path: { picture_id: id } })
        .then(c => [c])
        .catch(() => []),
  })
  return (
    <section aria-labelledby="library-check" className="grid gap-2">
      <h2 id="library-check" className="type-heading">
        Library check
      </h2>
      <DataView
        state={load}
        isEmpty={kept => kept.length === 0}
        skeleton={<Skeleton className="h-16 w-full" />}
        empty={<EmptyState title="No check">The library has not checked this picture yet.</EmptyState>}
      >
        {(kept: CheckOut[]) =>
          kept.map(c => (
            <PropertyList
              key={c.picture_id}
              label="Library check"
              items={[
                { term: 'Verdict', value: verdictWords[c.verdict] ?? c.verdict },
                { term: 'Closest concept', value: `${c.best_concept ?? 'none'}, score ${c.best_score ?? 'none'}` },
                {
                  term: 'Its own concept',
                  value: c.own_score === null ? 'No reference picture yet' : `score ${c.own_score.toFixed(2)}, rank ${c.own_rank}`,
                },
              ]}
            />
          ))
        }
      </DataView>
    </section>
  )
}

/** Whether the agent that drew the picture knows of a decision, for a person who wonders why it keeps drawing it so. */
function toldWord(told: NonNullable<DecisionOut['told']>, answer: string): string {
  if (told === 'sent') return 'Told'
  if (told === 'replaced') return 'Not told: replaced by a later decision'
  if (told === 'refused') return `Refused it. ${answer}`
  return answer ? `Not told yet, trying again. ${answer}` : 'Not told yet'
}

function History({ id }: { id: number }) {
  const load = useLoad({
    queryKey: keys.decisions(id),
    queryFn: () => api.get('/api/pictures/{picture_id}/decisions', { path: { picture_id: id } }),
  })
  return (
    <section aria-labelledby="decision-history" className="grid gap-3">
      <h2 id="decision-history" className="type-heading">
        Decision history
      </h2>
      <DataView
        state={load}
        isEmpty={(events: DecisionOut[]) => events.length === 0}
        skeleton={<Skeleton className="h-20 w-full" />}
        empty={
          <EmptyState title="No recorded decisions">
            Imported approval is not an invented review. New decisions and restarts appear here with their source and notes.
          </EmptyState>
        }
      >
        {(events: DecisionOut[]) => (
          <ol className="grid gap-3">
            {events.map((event, index) => (
              <li key={`${event.picture_id}-${event.created}-${index}`} className="grid gap-1">
                <h3 className="type-label">
                  {statusWord(event.status)} on {format.dateTime(event.created)}
                </h3>
                <PropertyList
                  label={`${statusWord(event.status)} on ${format.dateTime(event.created)}`}
                  items={[
                    { term: 'By', value: event.actor },
                    ...(event.reason ? [{ term: 'Reason', value: reasonWord(event.reason) }] : []),
                    { term: 'Note', value: event.note || 'No note was recorded.' },
                    ...(event.told ? [{ term: 'strata-agent', value: toldWord(event.told, event.answer) }] : []),
                  ]}
                />
              </li>
            ))}
          </ol>
        )}
      </DataView>
    </section>
  )
}

type RejectFormProps = {
  review: AsyncAction<[]>
  phase: Phase
  disabled: boolean
  onReject: (note: string, reason: Reason) => void
  onCancel: () => void
}

function RejectForm({ review, phase, disabled, onReject, onCancel }: RejectFormProps) {
  // Every field is disabled while its request is in flight; the Cancel button can only dismiss an unsent form.
  const [note, setNote] = useState('')
  const [reason, setReason] = useState<Reason>('')
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    // AsyncButton is disabled while pending; also guard a form submission from another control or an Enter key.
    if (!disabled) onReject(note.trim(), reason)
  }
  return (
    <form onSubmit={onSubmit} className="grid gap-3">
      <Field label="Reason">
        <NativeSelect value={reason} disabled={disabled} onChange={event => setReason(event.target.value as Reason)}>
          {reasons.map(r => (
            <option key={r} value={r}>
              {reasonWord(r)}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field
        label="In your own words (optional)"
        hint="Kept with the decision, up to 500 characters. If strata-agent drew the picture, it is told both."
        error={review.fieldErrors.note}
      >
        <Input
          value={note}
          maxLength={500}
          disabled={disabled}
          onChange={event => {
            setNote(event.target.value)
            review.clearFieldError('note')
          }}
          autoComplete="off"
        />
      </Field>
      <div className="flex flex-wrap gap-3">
        <AsyncButton
          type="submit"
          variant="outline"
          phase={phase}
          error={phase === 'error' ? review.error : undefined}
          disabled={disabled}
          labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
        />
        <AsyncButton
          type="button"
          variant="outline"
          phase="idle"
          labels={{ idle: 'Cancel', pending: 'Cancelling…', done: 'Cancelled' }}
          onClick={onCancel}
          disabled={disabled}
        />
      </div>
      {phase === 'error' && <p className="type-body-sm text-danger">{review.error} The picture was not rejected.</p>}
    </form>
  )
}
