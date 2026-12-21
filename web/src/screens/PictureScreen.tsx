// The one question: "Is this the picture we want, and may it be used?" Show the SVG,
// its structured brief and where it came from, then the immutable evidence of the decision.
// Every read is a DataView: loading, failed, empty and candidate states are all intentional.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useRef, useState } from 'react'
import { useParams } from 'react-router'
import {
  AsyncButton,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  PageHeader,
  PropertyList,
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, orMissing, pictureUrl, type DecisionOut, type PictureDetail, statusWord } from '../api'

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
  const load = useLoad({ queryKey: keys.picture(id), queryFn: () => api.get('/api/pictures/{picture_id}', { path: { picture_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<PictureSkeleton />}
      empty={<EmptyState title="No such picture">The library has no picture with that number.</EmptyState>}
    >
      {p => <PictureView p={p} />}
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

function PictureView({ p }: { p: PictureDetail }) {
  const queryClient = useQueryClient()
  const approved = p.status === 'approved'
  const verb = useRef(approved)
  const intent = useRef(p.status)
  const [showReject, setShowReject] = useState(false)
  const canApprove = p.status !== 'rejected'
  const decide = useAsyncAction(async () => {
    await api.post(verb.current ? '/api/pictures/{picture_id}/unapprove' : '/api/pictures/{picture_id}/approve', {
      path: { picture_id: p.id },
    })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.pictures }),
      queryClient.invalidateQueries({ queryKey: keys.picture(p.id) }),
      queryClient.invalidateQueries({ queryKey: keys.decisions(p.id) }),
      queryClient.invalidateQueries({ queryKey: keys.system }),
    ])
  })
  const reopen = useAsyncAction(async () => {
    await api.post('/api/pictures/{picture_id}/unapprove', { path: { picture_id: p.id } })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.pictures }),
      queryClient.invalidateQueries({ queryKey: keys.picture(p.id) }),
      queryClient.invalidateQueries({ queryKey: keys.decisions(p.id) }),
      queryClient.invalidateQueries({ queryKey: keys.system }),
    ])
  })
  const action = p.status === 'rejected' ? reopen : decide
  const operation = action.phase === 'idle' ? p.status : intent.current
  const labels =
    operation === 'approved'
      ? { idle: 'Unapprove', pending: 'Unapproving…', done: 'Unapproved' }
      : operation === 'rejected'
        ? { idle: 'Reopen for review', pending: 'Reopening…', done: 'Reopened' }
        : operation === 'superseded'
          ? { idle: 'Restore this version', pending: 'Restoring…', done: 'Restored' }
          : { idle: 'Approve', pending: 'Approving…', done: 'Approved' }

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
                phase={action.phase}
                error={action.error}
                onClick={() => {
                  verb.current = approved
                  intent.current = p.status
                  void action.run()
                }}
                labels={labels}
              />
            )}
            {p.status === 'candidate' && !showReject && (
              <AsyncButton
                variant="outline"
                phase="idle"
                labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
                onClick={() => setShowReject(true)}
              />
            )}
          </div>
        }
      />
      {decide.phase === 'error' && <p className="type-body-sm text-danger">{decide.error} The decision was not saved.</p>}
      {reopen.phase === 'error' && <p className="type-body-sm text-danger">{reopen.error} The picture was not reopened.</p>}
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
          { term: 'Added', value: format.dateTime(p.created) },
          { term: 'SVG SHA-256', value: p.svg_sha256 },
        ]}
      />
      {p.status === 'candidate' && showReject && (
        <RejectForm id={p.id} onDone={() => setShowReject(false)} onCancel={() => setShowReject(false)} />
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
      <ButtonLink to="/" variant="outline">
        Back to the library
      </ButtonLink>
    </>
  )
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
                    { term: 'Note', value: event.note || 'No note was recorded.' },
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

function RejectForm({ id, onDone, onCancel }: { id: number; onDone: () => void; onCancel: () => void }) {
  const queryClient = useQueryClient()
  const [note, setNote] = useState('')
  const reject = useAsyncAction(async () => {
    await api.post('/api/pictures/{picture_id}/reject', {
      path: { picture_id: id },
      json: { note: note.trim() },
    })
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.pictures }),
      queryClient.invalidateQueries({ queryKey: keys.picture(id) }),
      queryClient.invalidateQueries({ queryKey: keys.decisions(id) }),
      queryClient.invalidateQueries({ queryKey: keys.system }),
    ])
    onDone()
  })
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void reject.run()
  }
  return (
    <form onSubmit={onSubmit} className="grid gap-3">
      <Field
        label="Reason for rejection (optional)"
        hint="Keep an auditable reason, up to 500 characters. Approval or rejection does not change the SVG."
        error={reject.fieldErrors.note}
      >
        <Input
          value={note}
          maxLength={500}
          onChange={event => {
            setNote(event.target.value)
            reject.clearFieldError('note')
          }}
          autoComplete="off"
        />
      </Field>
      <div className="flex flex-wrap gap-3">
        <AsyncButton
          type="submit"
          variant="outline"
          phase={reject.phase}
          error={reject.error}
          labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
        />
        <AsyncButton
          type="button"
          variant="outline"
          phase="idle"
          labels={{ idle: 'Cancel', pending: 'Cancelling…', done: 'Cancelled' }}
          onClick={onCancel}
        />
      </div>
      {reject.phase === 'error' && <p className="type-body-sm text-danger">{reject.error} The picture was not rejected.</p>}
    </form>
  )
}
