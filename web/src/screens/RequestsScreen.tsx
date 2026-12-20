// The one question: "What has been asked for, and has it been answered?" The finding says how many
// asks are still open; then the next questions in the order a person asks them: ask for another
// (the form, the one filled button), and what has been asked so far (the list, newest first, each
// with its answer: the approved picture that fits, "not approved yet", or still open).
//
// An answer is read from the library when the list is read, never stored, so approving a picture on
// its page answers the asks for it without any further step. A removal is reversible for a few
// seconds (useUndoable -> UndoBar) and only then sent.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'
import {
  apiPage,
  AsyncButton,
  EmptyState,
  Field,
  format,
  InfiniteList,
  Input,
  NativeSelect,
  PageHeader,
  RowAction,
  Skeleton,
  UndoBar,
  useAsyncAction,
  useInfiniteLoad,
  useLoad,
  useUndoable,
} from 'strata-react'
import { api, keys, limits, pictureUrl, requestProblem, type RequestOut, stateWord } from '../api'

/** Asks per page. */
export const PAGE_SIZE = 20

const key = (r: RequestOut) => String(r.id)

export function RequestsScreen() {
  const undoable = useUndoable()
  const queryClient = useQueryClient()
  const facets = useLoad({ queryKey: keys.facets, queryFn: () => api.get('/api/pictures/facets') })
  const list = useInfiniteLoad({
    queryKey: keys.requests,
    queryFn: ({ cursor, signal }) =>
      api.get('/api/requests', { query: { after: cursor === undefined ? null : Number(cursor), limit: PAGE_SIZE }, signal }),
    itemKey: (r: RequestOut) => key(r),
    ...apiPage<RequestOut>(),
  })

  const remove = (r: RequestOut) =>
    undoable.schedule({
      id: key(r),
      ids: [key(r)],
      message: `Removed the request for “${r.name}”.`,
      failure: `The request for “${r.name}” is back: removing it did not go through.`,
      commit: async () => {
        try {
          await api.delete('/api/requests/{request_id}', { path: { request_id: r.id } })
        } finally {
          await queryClient.invalidateQueries({ queryKey: keys.requests })
          await queryClient.invalidateQueries({ queryKey: keys.system })
        }
      },
    })

  const items = list.status === 'ready' ? list.data.filter(r => !undoable.isRemoved(key(r))) : []
  const shown = list.status === 'ready' ? { ...list, data: items } : list
  const open = items.filter(r => r.state !== 'answered').length
  const looks = facets.status === 'ready' ? facets.data.looks.map(l => l.name) : []

  return (
    <>
      <PageHeader
        title="Requests"
        scope="Pictures someone asked for, newest first"
        finding={
          list.status === 'ready'
            ? {
                text:
                  items.length === 0
                    ? 'Nothing has been asked for yet.'
                    : open === 0
                      ? 'Every request listed has its answer.'
                      : `${format.count(open, 'request')} still without an approved picture.`,
              }
            : undefined
        }
      />
      <RequestForm looks={looks} />
      <section aria-labelledby="asked" className="grid gap-3">
        <h2 id="asked" className="type-heading">
          Asked so far
        </h2>
        <InfiniteList
          state={shown}
          label="Requests, newest first"
          moreLabel="Show older requests"
          scroll="page"
          listClassName="grid gap-0 divide-y divide-border"
          skeleton={<RowsSkeleton rows={5} />}
          moreSkeleton={<RowsSkeleton />}
          empty={<EmptyState title="Nothing asked for yet">Ask for a picture with the form above, or with etch request NAME.</EmptyState>}
          end="That is every request."
        >
          {r => <RequestRow r={r} onRemove={() => remove(r)} />}
        </InfiniteList>
      </section>
      <UndoBar undoable={undoable} />
    </>
  )
}

function RequestRow({ r, onRemove }: { r: RequestOut; onRemove: () => void }) {
  return (
    <div className="flex items-center gap-4 py-2 type-body-sm">
      {r.picture_id !== null ? (
        <Link to={`/pictures/${r.picture_id}`} aria-label={`The picture for ${r.name}`}>
          <img src={pictureUrl(r.picture_id, 64)} alt="" width={32} height={32} className="size-8 object-contain" />
        </Link>
      ) : (
        <span className="size-8" aria-hidden />
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{r.name}</span>
        <span className="block truncate text-muted-foreground">
          {stateWord(r.state)}
          {r.audience ? ` · look ${r.audience}` : ''}
          {r.note ? ` · ${r.note}` : ''}
        </span>
      </span>
      <span className="hidden w-40 shrink-0 text-right text-muted-foreground tabular-nums sm:block">{format.dateTime(r.created)}</span>
      <RowAction label="Remove" subject={r.name} onClick={onRemove} />
    </div>
  )
}

/** Mirrors RequestRow: the same heights and column widths, so nothing moves when the rows arrive. */
function RowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="grid" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-4 py-2">
          <Skeleton className="size-8" />
          <Skeleton className="h-8 flex-1" />
          <Skeleton className="hidden h-3.5 w-40 sm:block" />
        </div>
      ))}
    </div>
  )
}

/** Ask for a picture. Its own component so typing does not re-render the list. */
export function RequestForm({ looks }: { looks: string[] }) {
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const [look, setLook] = useState('')
  const [note, setNote] = useState('')

  const ask = useAsyncAction(
    async () => {
      await api.post('/api/requests', { json: { name: name.trim(), audience: look || null, note: note.trim() } })
      setName('')
      setNote('')
      await queryClient.invalidateQueries({ queryKey: keys.requests })
      await queryClient.invalidateQueries({ queryKey: keys.system })
    },
    { validate: () => ({ name: requestProblem('name', name), note: requestProblem('note', note) }) },
  )

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void ask.run()
  }

  return (
    <section aria-labelledby="ask" className="grid gap-3">
      <h2 id="ask" className="type-heading">
        Ask for a picture
      </h2>
      <form onSubmit={onSubmit} noValidate className="grid gap-4 sm:grid-cols-2">
        <Field
          label="What should it show?"
          hint={`A word or two, such as “cat”. Up to ${limits.name} characters.`}
          error={ask.fieldErrors.name}
        >
          <Input
            value={name}
            onChange={e => {
              setName(e.target.value)
              ask.clearFieldError('name')
            }}
            autoComplete="off"
          />
        </Field>
        <Field label="In which look?" hint="Leave it as it is to take the default look from Settings.">
          <NativeSelect value={look} onChange={e => setLook(e.target.value)}>
            <option value="">The default look</option>
            {looks.map(l => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field
          label="Anything to add?"
          hint={`Who it is for, or what it is for. Up to ${limits.note} characters.`}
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
            labels={{ idle: 'Ask for picture', pending: 'Asking…', done: 'Asked' }}
          />
          {ask.phase === 'error' && <p className="type-body-sm text-danger">{ask.error} Nothing was kept.</p>}
        </div>
      </form>
    </section>
  )
}
