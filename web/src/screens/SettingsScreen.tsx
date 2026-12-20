// The one question: "How is the app set up, and how do I change it?" Two tabs whose choice lives
// in the URL (?tab=appearance), so a link can open either one. General is a form over the server's
// settings: the fields start from what the server holds (rendered inside DataView's ready state,
// so they are never blank while loading), problems are said under the field they belong to (the
// action's `validate`), a fixed set of values is a ChoiceGroup typed by the server's enum, and
// saving is one AsyncButton through Saving… and Saved. Appearance is Strata's ColorSchemeChoice,
// which ThemeProvider (main.tsx) keeps in this browser.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import {
  AsyncButton,
  ColorSchemeChoice,
  DataView,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Skeleton,
  Tabs,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, type Settings } from '../api'

const tabs = [
  { value: 'general', label: 'General' },
  { value: 'appearance', label: 'Appearance' },
]

export function SettingsScreen() {
  return (
    <>
      <PageHeader title="Settings" scope="Saved on this computer, for every browser that opens the app" />
      <Tabs param="tab" items={tabs} label="Settings">
        {tab => (tab === 'appearance' ? <Appearance /> : <General />)}
      </Tabs>
    </>
  )
}

function General() {
  const load = useLoad({ queryKey: keys.settings, queryFn: () => api.get('/api/settings') })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<FormSkeleton />}
      empty={<EmptyState title="No settings">The server sent none.</EmptyState>}
    >
      {s => <SettingsForm current={s} />}
    </DataView>
  )
}

/** Mirrors the form: the look field with its hint, then the button. Heights are the controls' own
 *  (--control-h), so the skeleton follows the app's density. */
function FormSkeleton() {
  return (
    <div className="grid max-w-xl gap-6" aria-hidden>
      <div className="grid gap-1.5">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-(--control-h) w-full" />
        <Skeleton className="h-4 w-3/4" />
      </div>
      <Skeleton className="h-(--control-h) w-32" />
    </div>
  )
}

export function SettingsForm({ current }: { current: Settings }) {
  const queryClient = useQueryClient()
  const [look, setLook] = useState(current.default_look)

  const save = useAsyncAction(
    async () => {
      await api.put('/api/settings', { json: { default_look: look.trim() } })
      // Everything that reads the settings reads again.
      await queryClient.invalidateQueries({ queryKey: keys.settings })
    },
    { validate: () => ({ default_look: look.trim() ? undefined : 'Enter the name of a look, such as noto.' }) },
  )

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void save.run()
  }

  return (
    <form onSubmit={onSubmit} noValidate className="grid max-w-xl gap-6">
      <Field
        label="Default look"
        hint="The look a request is answered in when it names none, such as noto or lucide."
        error={save.fieldErrors.default_look}
      >
        <Input
          value={look}
          onChange={e => {
            setLook(e.target.value)
            save.clearFieldError('default_look')
          }}
          autoComplete="off"
        />
      </Field>
      <div className="flex flex-wrap items-center gap-3">
        <AsyncButton
          type="submit"
          variant="default"
          phase={save.phase}
          error={save.error}
          labels={{ idle: 'Save settings', pending: 'Saving…', done: 'Saved' }}
        />
        {save.phase === 'error' && <p className="type-body-sm text-danger">{save.error} The settings were not changed.</p>}
      </div>
    </form>
  )
}

function Appearance() {
  return (
    <div className="grid max-w-xl gap-3">
      <ColorSchemeChoice legend="Colour scheme" />
      <p className="type-body-sm text-muted-foreground">Kept in this browser only.</p>
    </div>
  )
}
