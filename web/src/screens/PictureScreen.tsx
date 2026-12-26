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
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, pictureUrl, type PictureDetail, type Reason, reasonWord, reasons, statusWord } from '../api'
import { Brief, CheckSection, DrawingSection, History, Others, Provenance, Regions } from './PictureDetails'

export function describePicture(p: PictureDetail): string {
  if (p.decided) return `${statusWord(p.status)} on ${format.dateTime(p.decided)}.`
  return `${statusWord(p.status)}: imported with the library, no decision made here yet.`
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
      <Brief p={p} />
      <Provenance p={p} />
      {p.drawing && <DrawingSection d={p.drawing} />}
      {p.status === 'candidate' && <CheckSection id={p.id} />}
      <Others p={p} />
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
      <Regions p={p} />
      <History id={p.id} />
      <div className="flex flex-wrap gap-3">
        <ButtonLink to={`/pictures/${p.id}/parts`} variant="outline">
          Moving parts
        </ButtonLink>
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
