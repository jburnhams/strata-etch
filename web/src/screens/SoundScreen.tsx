// The one question: "Is this the take we want for this thing and action, and may an app be given it?"
// Shows the audio player, review decisions (approve, reject with reason/note, reopen, prefer), the
// public `/api/v1/sounds/best.wav` contract, tags, linked asset/clip metadata, sibling takes and history.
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
  MediaPlayer,
  NativeSelect,
  PageHeader,
  PropertyList,
  Skeleton,
  TextLink,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, orMissing, type Reason, reasonWord, reasons } from '../api'
import {
  assetLink,
  describeSound,
  familyWord,
  formatDuration,
  type SoundDetail,
  soundKeys,
  soundStatusWords,
  soundWavUrl,
  v1SoundPath,
} from '../sounds'

type SoundActionRequest = { kind: 'approve' | 'reopen' | 'prefer' } | { kind: 'reject'; reason: Reason; note: string }

export function SoundScreen() {
  const id = Number(useParams().id)
  const load = useLoad({ queryKey: soundKeys.sound(id), queryFn: () => api.get('/api/sounds/{sound_id}', { path: { sound_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<SoundSkeleton />}
      empty={<EmptyState title="No such sound">The library has no sound with that number.</EmptyState>}
    >
      {s => <SoundView key={s.id} s={s} />}
    </DataView>
  )
}

function SoundSkeleton() {
  return (
    <div className="grid gap-6" aria-hidden>
      <Skeleton className="h-12 w-64" />
      <Skeleton className="h-16 w-full max-w-xl" />
      <Skeleton className="h-48 w-full" />
    </div>
  )
}

function useSoundDecision(id: number, onDone: () => void) {
  const queryClient = useQueryClient()
  const request = useRef<SoundActionRequest>({ kind: 'approve' })
  const action = useAsyncAction(async () => {
    const req = request.current
    const updated =
      req.kind === 'reject'
        ? await api.post('/api/sounds/{sound_id}/reject', { path: { sound_id: id }, json: { reason: req.reason, note: req.note } })
        : req.kind === 'approve'
          ? await api.post('/api/sounds/{sound_id}/approve', { path: { sound_id: id }, json: { note: '' } })
          : req.kind === 'reopen'
            ? await api.post('/api/sounds/{sound_id}/reopen', { path: { sound_id: id }, json: { note: '' } })
            : await api.post('/api/sounds/{sound_id}/prefer', { path: { sound_id: id } })
    queryClient.setQueryData(soundKeys.sound(id), updated)
    void queryClient.invalidateQueries({ queryKey: soundKeys.sounds })
    onDone()
  })
  return {
    ...action,
    start: (next: SoundActionRequest) => {
      request.current = next
      void action.run()
    },
  }
}

function SoundView({ s }: { s: SoundDetail }) {
  const [showReject, setShowReject] = useState(false)
  const [active, setActive] = useState<SoundActionRequest['kind'] | null>(null)
  const decision = useSoundDecision(s.id, () => setShowReject(false))
  const pending = decision.phase === 'pending'
  const asset = assetLink(s)

  const primaryKind: 'approve' | 'reopen' | 'prefer' | null =
    s.status === 'candidate' || s.status === 'superseded' ? 'approve' : s.status === 'rejected' ? 'reopen' : s.preferred ? null : 'prefer'
  const primaryLabels =
    primaryKind === 'prefer'
      ? { idle: 'Prefer this take', pending: 'Saving…', done: 'Preferred' }
      : primaryKind === 'reopen'
        ? { idle: 'Reopen for review', pending: 'Reopening…', done: 'Reopened' }
        : s.status === 'superseded'
          ? { idle: 'Restore this take', pending: 'Restoring…', done: 'Restored' }
          : { idle: 'Approve', pending: 'Approving…', done: 'Approved' }

  const runAction = (req: SoundActionRequest) => {
    setActive(req.kind)
    decision.start(req)
  }

  return (
    <div className="grid gap-8">
      <PageHeader
        title={`${s.name} — ${s.action}`}
        scope={`${soundStatusWords[s.status]} · ${familyWord(s.family)}`}
        finding={{ text: describeSound(s) }}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {primaryKind && (
              <AsyncButton
                variant="default"
                phase={active === primaryKind ? decision.phase : 'idle'}
                error={active === primaryKind ? decision.error : undefined}
                disabled={pending}
                labels={primaryLabels}
                onClick={() => runAction({ kind: primaryKind })}
              />
            )}
            {s.status === 'approved' && (
              <AsyncButton
                variant="outline"
                phase={active === 'reopen' ? decision.phase : 'idle'}
                error={active === 'reopen' ? decision.error : undefined}
                disabled={pending}
                labels={{ idle: 'Put back to waiting', pending: 'Saving…', done: 'Waiting' }}
                onClick={() => runAction({ kind: 'reopen' })}
              />
            )}
            {s.status === 'candidate' && !showReject && (
              <AsyncButton
                variant="outline"
                phase="idle"
                disabled={pending}
                labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
                onClick={() => setShowReject(true)}
              />
            )}
          </div>
        }
      />
      {decision.phase === 'error' && active !== 'reject' && (
        <p role="alert" className="type-body-sm text-danger">
          {decision.error} Nothing was changed.
        </p>
      )}
      <MediaPlayer kind="audio" controls="strata" src={soundWavUrl(s.id)} label={`${s.name} ${s.action}`} className="max-w-xl" />
      {s.status === 'candidate' && showReject && (
        <SoundRejectForm
          phase={active === 'reject' ? decision.phase : 'idle'}
          error={active === 'reject' ? decision.error : undefined}
          disabled={pending}
          onReject={(reason, note) => runAction({ kind: 'reject', reason, note })}
          onCancel={() => setShowReject(false)}
        />
      )}
      <section aria-labelledby="use-sound" className="grid gap-3">
        <h2 id="use-sound" className="type-heading">
          Use it in an app
        </h2>
        <code className="overflow-x-auto rounded-control bg-muted p-3 type-body-sm">GET {v1SoundPath(s)}</code>
        <div className="flex flex-wrap gap-3">
          <ButtonLink href={soundWavUrl(s.id)} download={`${s.name}-${s.action}-${s.id}.wav`} variant="outline">
            Download WAV
          </ButtonLink>
          <ButtonLink to="/sounds" variant="outline">
            Back to sounds
          </ButtonLink>
        </div>
      </section>
      <SoundTagsForm key={s.tags.join(' ')} s={s} />
      <PropertyList
        label="About this sound"
        items={[
          { term: 'Concept', value: <TextLink to={`/concepts/${s.concept_id}`}>{s.name}</TextLink> },
          { term: 'Action', value: s.action },
          { term: 'Family', value: familyWord(s.family) },
          { term: 'Linked asset', value: asset ? <TextLink to={asset.to}>{asset.label}</TextLink> : null },
          { term: 'Animation clip', value: orMissing(s.clip) },
          { term: 'Clip offset', value: formatDuration(s.at) },
          { term: 'Duration', value: formatDuration(s.duration_s) },
          { term: 'Tags', value: orMissing(s.tags.join(', ')) },
          { term: 'Origin', value: s.origin },
          { term: 'Source', value: s.source },
          { term: 'Source ref', value: orMissing(s.source_ref) },
          { term: 'Licence', value: s.licence },
          { term: 'SHA-256', value: s.sha256 },
          { term: 'Added', value: format.dateTime(s.created) },
        ]}
      />
      {s.others.length > 0 && (
        <section aria-labelledby="sound-others" className="grid gap-3">
          <h2 id="sound-others" className="type-heading">
            Other takes for {s.name} — {s.action}
          </h2>
          <ul className="grid gap-2">
            {s.others.map(other => (
              <li key={other.id} className="type-body-sm">
                <TextLink to={`/sounds/${other.id}`}>Take #{other.id}</TextLink>{' '}
                <span className="text-muted-foreground">
                  {soundStatusWords[other.status]} · {formatDuration(other.duration_s)}
                  {other.tags.length > 0 ? ` · ${other.tags.join(', ')}` : ''}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {s.decisions.length > 0 && (
        <section aria-labelledby="sound-decisions" className="grid gap-3">
          <h2 id="sound-decisions" className="type-heading">
            Decision history
          </h2>
          <ol className="grid gap-2">
            {s.decisions.toReversed().map((d, index) => (
              <li key={`${d.created}-${index}`} className="type-body-sm">
                {soundStatusWords[d.status]}, {format.dateTime(d.created)} ({d.actor})
                {(d.reason || d.note) && (
                  <span className="block text-muted-foreground">
                    {[d.reason ? reasonWord(d.reason as Reason) : '', d.note].filter(Boolean).join(' · ')}
                  </span>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}

function SoundRejectForm({
  phase,
  error,
  disabled,
  onReject,
  onCancel,
}: {
  phase: 'idle' | 'pending' | 'done' | 'error'
  error: string | undefined
  disabled: boolean
  onReject: (reason: Reason, note: string) => void
  onCancel: () => void
}) {
  const [reason, setReason] = useState<Reason>('')
  const [note, setNote] = useState('')
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    onReject(reason, note.trim())
  }
  return (
    <form onSubmit={onSubmit} className="grid max-w-xl gap-3">
      <Field label="Reason">
        <NativeSelect value={reason} disabled={disabled} onChange={e => setReason(e.target.value as Reason)}>
          {reasons.map(r => (
            <option key={r} value={r}>
              {reasonWord(r)}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field label="In your own words (optional)" hint="Kept with the decision, up to 500 characters.">
        <Input value={note} maxLength={500} disabled={disabled} onChange={e => setNote(e.target.value)} autoComplete="off" />
      </Field>
      <div className="flex flex-wrap gap-3">
        <AsyncButton
          type="submit"
          variant="outline"
          phase={phase}
          error={error}
          disabled={disabled}
          labels={{ idle: 'Reject', pending: 'Rejecting…', done: 'Rejected' }}
        />
        <AsyncButton
          type="button"
          variant="outline"
          phase="idle"
          disabled={disabled}
          labels={{ idle: 'Cancel', pending: 'Cancelling…', done: 'Cancelled' }}
          onClick={onCancel}
        />
      </div>
      {phase === 'error' && <p className="type-body-sm text-danger">{error} The sound was not rejected.</p>}
    </form>
  )
}

function SoundTagsForm({ s }: { s: SoundDetail }) {
  const queryClient = useQueryClient()
  const [text, setText] = useState(s.tags.join(', '))
  const save = useAsyncAction(async () => {
    const updated = await api.put('/api/sounds/{sound_id}/tags', {
      path: { sound_id: s.id },
      json: { tags: text.split(',') },
    })
    queryClient.setQueryData(soundKeys.sound(s.id), updated)
    void queryClient.invalidateQueries({ queryKey: soundKeys.sounds })
  })
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void save.run()
  }
  return (
    <form onSubmit={onSubmit} className="grid max-w-xl gap-2">
      <Field label="Tags" hint="Commas between, such as soft, indoor, excited" error={save.error}>
        <Input value={text} onChange={e => setText(e.target.value)} autoComplete="off" />
      </Field>
      {text !== s.tags.join(', ') && (
        <AsyncButton type="submit" variant="outline" phase={save.phase} labels={{ idle: 'Save tags', pending: 'Saving…', done: 'Saved' }} />
      )}
    </form>
  )
}
