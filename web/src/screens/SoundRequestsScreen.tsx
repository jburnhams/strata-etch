// The one question: "What sounds have been asked for, and which have an approved take?"
// Mirrors RequestsScreen: form to ask for a sound by concept + taxonomy action, live-answered list,
// and reversible removals through useUndoable + UndoBar.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import {
  apiPage,
  AsyncButton,
  ButtonLink,
  EmptyState,
  Field,
  format,
  InfiniteList,
  Input,
  NativeSelect,
  PageHeader,
  RowAction,
  Skeleton,
  TextLink,
  UndoBar,
  useAsyncAction,
  useInfiniteLoad,
  useLoad,
  useUndoable,
} from 'strata-react'
import { api } from '../api'
import { type SoundAction, soundKeys, soundLimits, soundRequestProblem, type SoundRequestOut, soundRequestStateWord } from '../sounds'

export const SOUND_REQUEST_PAGE_SIZE = 20

const key = (r: SoundRequestOut) => String(r.id)

export function SoundRequestsScreen() {
  const undoable = useUndoable()
  const queryClient = useQueryClient()
  const actions = useLoad({ queryKey: soundKeys.actions, queryFn: () => api.get('/api/sounds/actions') })
  const list = useInfiniteLoad({
    queryKey: soundKeys.requests,
    queryFn: ({ cursor, signal }) =>
      api.get('/api/sound-requests', {
        query: { after: cursor === undefined ? null : Number(cursor), limit: SOUND_REQUEST_PAGE_SIZE },
        signal,
      }),
    itemKey: (r: SoundRequestOut) => key(r),
    ...apiPage<SoundRequestOut>(),
  })

  const remove = (r: SoundRequestOut) =>
    undoable.schedule({
      id: key(r),
      ids: [key(r)],
      message: `Removed the sound request for “${r.name} — ${r.action}”.`,
      failure: `The sound request for “${r.name} — ${r.action}” is back: removing it did not go through.`,
      commit: async () => {
        try {
          await api.delete('/api/sound-requests/{request_id}', { path: { request_id: r.id } })
        } finally {
          await queryClient.invalidateQueries({ queryKey: soundKeys.requests })
        }
      },
    })

  const items = list.status === 'ready' ? list.data.filter(r => !undoable.isRemoved(key(r))) : []
  const shown = list.status === 'ready' ? { ...list, data: items } : list
  const open = items.filter(r => r.state !== 'answered').length
  const knownActions = actions.status === 'ready' ? actions.data : []

  return (
    <>
      <PageHeader
        title="Sound requests"
        scope="Sounds someone asked for, newest first"
        finding={
          list.status === 'ready'
            ? {
                text:
                  items.length === 0
                    ? 'Nothing has been asked for yet.'
                    : open === 0
                      ? 'Every request listed has its answer.'
                      : `${format.count(open, 'request')} still without an approved sound.`,
              }
            : undefined
        }
        actions={
          <ButtonLink to="/sounds" variant="outline">
            All sounds
          </ButtonLink>
        }
      />
      <SoundRequestForm actions={knownActions} />
      <section aria-labelledby="sound-asked" className="grid gap-3">
        <h2 id="sound-asked" className="type-heading">
          Asked so far
        </h2>
        <InfiniteList
          state={shown}
          label="Sound requests, newest first"
          moreLabel="Show older requests"
          scroll="page"
          listClassName="grid gap-0 divide-y divide-border"
          skeleton={<RowsSkeleton rows={4} />}
          moreSkeleton={<RowsSkeleton />}
          empty={<EmptyState title="Nothing asked for yet">Ask for a sound with the form above.</EmptyState>}
          end="That is every sound request."
        >
          {r => <SoundRequestRow r={r} onRemove={() => remove(r)} />}
        </InfiniteList>
      </section>
      <UndoBar undoable={undoable} />
    </>
  )
}

function SoundRequestRow({ r, onRemove }: { r: SoundRequestOut; onRemove: () => void }) {
  const details = [soundRequestStateWord(r.state), r.clip ? `clip ${r.clip}` : '', r.tags.join(', '), r.note].filter(Boolean).join(' · ')
  return (
    <div className="flex flex-wrap items-center gap-4 py-2 type-body-sm">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">
            {r.name} — {r.action}
          </span>
          {r.sound_id !== null && <TextLink to={`/sounds/${r.sound_id}`}>Sound #{r.sound_id}</TextLink>}
        </div>
        <span className="block truncate text-muted-foreground">{details}</span>
      </div>
      <span className="hidden w-40 shrink-0 text-right text-muted-foreground tabular-nums sm:block">{format.dateTime(r.created)}</span>
      <RowAction label="Remove" subject={`${r.name} ${r.action}`} onClick={onRemove} />
    </div>
  )
}

function RowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="grid" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-4 py-2">
          <Skeleton className="h-8 flex-1" />
          <Skeleton className="hidden h-3.5 w-40 sm:block" />
        </div>
      ))}
    </div>
  )
}

function SoundRequestForm({ actions }: { actions: SoundAction[] }) {
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const [action, setAction] = useState('')
  const [clip, setClip] = useState('')
  const [tags, setTags] = useState('')
  const [note, setNote] = useState('')

  const ask = useAsyncAction(
    async () => {
      await api.post('/api/sound-requests', {
        json: {
          name: name.trim(),
          action: action.trim(),
          clip: clip.trim(),
          tags: tags
            .split(',')
            .map(t => t.trim())
            .filter(Boolean),
          note: note.trim(),
        },
      })
      setName('')
      setAction('')
      setClip('')
      setTags('')
      setNote('')
      await queryClient.invalidateQueries({ queryKey: soundKeys.requests })
    },
    {
      validate: () => ({
        name: soundRequestProblem('name', name),
        action: soundRequestProblem('action', action),
        clip: soundRequestProblem('clip', clip),
        note: soundRequestProblem('note', note),
      }),
    },
  )

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void ask.run()
  }

  return (
    <section aria-labelledby="ask-sound" className="grid gap-3">
      <h2 id="ask-sound" className="type-heading">
        Ask for a sound
      </h2>
      <form onSubmit={onSubmit} noValidate className="grid gap-4 sm:grid-cols-2">
        <Field label="Thing name" hint={`Such as “cat” or “frog”. Up to ${soundLimits.name} characters.`} error={ask.fieldErrors.name}>
          <Input
            value={name}
            onChange={e => {
              setName(e.target.value)
              ask.clearFieldError('name')
            }}
            autoComplete="off"
          />
        </Field>
        <Field label="Action" hint="From the sounds taxonomy." error={ask.fieldErrors.action}>
          <NativeSelect
            value={action}
            onChange={e => {
              setAction(e.target.value)
              ask.clearFieldError('action')
            }}
          >
            <option value="">Choose an action</option>
            {actions.map(a => (
              <option key={a.id} value={a.id}>
                {a.word}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Animation clip (optional)" hint={`Up to ${soundLimits.clip} characters.`} error={ask.fieldErrors.clip}>
          <Input
            value={clip}
            onChange={e => {
              setClip(e.target.value)
              ask.clearFieldError('clip')
            }}
            autoComplete="off"
          />
        </Field>
        <Field label="Tags (optional)" hint="Commas between, such as soft, splash.">
          <Input value={tags} onChange={e => setTags(e.target.value)} autoComplete="off" />
        </Field>
        <Field
          label="Anything to add?"
          hint={`Up to ${soundLimits.note} characters.`}
          error={ask.fieldErrors.note}
          className="sm:col-span-2"
        >
          <Input
            value={note}
            onChange={e => {
              setNote(e.target.value)
              ask.clearFieldError('note')
            }}
            autoComplete="off"
          />
        </Field>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <AsyncButton
            type="submit"
            variant="default"
            phase={ask.phase}
            error={ask.error}
            labels={{ idle: 'Ask for sound', pending: 'Asking…', done: 'Asked' }}
          />
          {ask.phase === 'error' && <p className="type-body-sm text-danger">{ask.error} Nothing was kept.</p>}
        </div>
      </form>
    </section>
  )
}
