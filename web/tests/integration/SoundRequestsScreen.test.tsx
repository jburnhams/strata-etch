import { afterEach, describe, expect, it, vi } from 'vite-plus/test'
import { initialSoundRequests } from '../../src/mocks/sounds/fixtures'
import {
  soundMock,
  soundRequestAskFails,
  soundRequestRemoveFails,
  soundRequestsEmpty,
  soundRequestsError,
} from '../../src/mocks/sounds/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

afterEach(() => {
  vi.useRealTimers()
})

describe('Sound requests', () => {
  it('lists requests newest first and creates one answered live', async () => {
    const { user } = openApp('/sounds/requests')
    expect(await screen.findByText('2 requests still without an approved sound.')).toBeInTheDocument()
    const list = await screen.findByRole('list', { name: 'Sound requests, newest first' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(within(rows[2]).getByRole('link', { name: 'Sound #1' })).toHaveAttribute('href', '/sounds/1')

    await screen.findByRole('option', { name: 'croak' })
    await user.type(screen.getByRole('textbox', { name: 'Thing name' }), 'frog')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Action' }), 'croak')
    await user.type(screen.getByRole('textbox', { name: 'Animation clip (optional)' }), 'hop')
    await user.type(screen.getByRole('textbox', { name: 'Tags (optional)' }), 'wet, loud')
    await user.type(screen.getByRole('textbox', { name: 'Anything to add?' }), 'Pond bounce')
    await user.click(screen.getByRole('button', { name: 'Ask for sound' }))
    expect(await screen.findByText('Asked', { selector: '[role=status]' })).toBeInTheDocument()
    await waitFor(() =>
      expect(soundMock.requests[0]).toMatchObject({ name: 'frog', action: 'croak', clip: 'hop', tags: ['wet', 'loud'], state: 'answered' }),
    )
  })

  it('validates fields and reports ask failures', async () => {
    const { user } = openApp('/sounds/requests')
    await user.click(await screen.findByRole('button', { name: 'Ask for sound' }))
    expect(screen.getByRole('textbox', { name: 'Thing name' })).toBeInvalid()
    expect(screen.getByRole('combobox', { name: 'Action' })).toBeInvalid()
    await user.type(screen.getByRole('textbox', { name: 'Thing name' }), 'dog')
    await screen.findByRole('option', { name: 'bark' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Action' }), 'bark')
    await user.click(screen.getByRole('textbox', { name: 'Animation clip (optional)' }))
    await user.paste('c'.repeat(81))
    await user.click(screen.getByRole('textbox', { name: 'Anything to add?' }))
    await user.paste('n'.repeat(301))
    await user.click(screen.getByRole('button', { name: 'Ask for sound' }))
    expect(screen.getByRole('textbox', { name: 'Animation clip (optional)' })).toBeInvalid()
    expect(screen.getByRole('textbox', { name: 'Anything to add?' })).toBeInvalid()

    await user.clear(screen.getByRole('textbox', { name: 'Animation clip (optional)' }))
    await user.clear(screen.getByRole('textbox', { name: 'Anything to add?' }))
    server.use(soundRequestAskFails)
    await user.click(screen.getByRole('button', { name: 'Ask for sound' }))
    expect(await screen.findByText('The server could not answer (503). Nothing was kept.')).toBeInTheDocument()
  })

  it('removes with undo and restores on server failure', async () => {
    const undo = openApp('/sounds/requests')
    await undo.user.click(await screen.findByRole('button', { name: 'Remove whale bounce' }))
    expect(await screen.findByText('Removed the sound request for “whale — bounce”.')).toBeInTheDocument()
    await undo.user.click(screen.getByRole('button', { name: 'Undo' }))
    expect(await screen.findByRole('button', { name: 'Remove whale bounce' })).toBeInTheDocument()
    undo.unmount()

    server.use(soundRequestRemoveFails)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fail = openApp('/sounds/requests', { user: { advanceTimers: vi.advanceTimersByTime } })
    await fail.user.click(await screen.findByRole('button', { name: 'Remove whale bounce' }))
    await vi.advanceTimersByTimeAsync(8000)
    expect(await screen.findByText(/is back: removing it did not go through\./)).toBeInTheDocument()
  })

  it('pages long lists and handles answered, empty and error states', async () => {
    soundMock.requests = initialSoundRequests.filter(r => r.state === 'answered')
    const answered = openApp('/sounds/requests')
    expect(await answered.findByText('Every request listed has its answer.')).toBeInTheDocument()
    answered.unmount()

    soundMock.requests = Array.from({ length: 25 }, (_, i) => ({
      ...initialSoundRequests[0],
      id: 25 - i,
      name: `sound ${25 - i}`,
    }))
    const paged = openApp('/sounds/requests')
    const list = await paged.findByRole('list', { name: 'Sound requests, newest first' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(20)
    await paged.user.click(screen.getByRole('button', { name: 'Show older requests' }))
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(25))
    paged.unmount()

    server.use(soundRequestsEmpty)
    const empty = openApp('/sounds/requests')
    expect(await empty.findByText('Nothing asked for yet')).toBeInTheDocument()
    empty.unmount()

    server.use(soundRequestsError)
    openApp('/sounds/requests')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
