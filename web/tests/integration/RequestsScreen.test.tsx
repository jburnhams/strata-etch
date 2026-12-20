import { afterEach, describe, expect, it, vi } from 'vite-plus/test'
import { initialRequests } from '../../src/mocks/fixtures'
import { askFails, removeFails, requestsEmpty, requestsError } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { mock, server } from '../utils/server'

afterEach(() => {
  vi.useRealTimers()
})

describe('Requests', () => {
  it('lists what was asked, newest first, each with its answer', async () => {
    openApp('/requests')
    expect(await screen.findByText('2 requests still without an approved picture.')).toBeInTheDocument()
    const list = await screen.findByRole('list', { name: 'Requests, newest first' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(rows.map(r => r.querySelector('.font-medium')?.textContent)).toEqual(['unicorn', 'banana', 'cat'])
    expect(rows[0]).toHaveTextContent('No picture yet · for a story')
    expect(rows[1]).toHaveTextContent('A picture exists, not approved yet · look lucide')
    expect(within(rows[2]).getByRole('link', { name: 'The picture for cat' })).toHaveAttribute('href', '/pictures/1')
  })

  it('asks for a picture, and the answer is there at once when the library holds it', async () => {
    const { user } = openApp('/requests')
    await user.type(await screen.findByRole('textbox', { name: 'What should it show?' }), 'dog')
    await user.type(screen.getByRole('textbox', { name: 'Anything to add?' }), 'farm')
    await user.click(screen.getByRole('button', { name: 'Ask for picture' }))
    expect(await screen.findByText('Asked', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.requests[0]).toMatchObject({ name: 'dog', note: 'farm', state: 'answered' })
    expect(await screen.findByRole('link', { name: 'The picture for dog' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'What should it show?' })).toHaveValue('')
  })

  it('asks in a chosen look', async () => {
    const { user } = openApp('/requests')
    await screen.findByRole('option', { name: 'lucide' }) // the looks come from the library's facets
    await user.selectOptions(screen.getByRole('combobox', { name: 'In which look?' }), 'lucide')
    await user.type(screen.getByRole('textbox', { name: 'What should it show?' }), 'unicorn')
    await user.click(screen.getByRole('button', { name: 'Ask for picture' }))
    await waitFor(() => expect(mock.requests[0]).toMatchObject({ name: 'unicorn', audience: 'lucide' }))
  })

  it('says under the field what is wrong and sends nothing', async () => {
    const { user } = openApp('/requests')
    const name = await screen.findByRole('textbox', { name: 'What should it show?' })
    await user.click(screen.getByRole('button', { name: 'Ask for picture' }))
    expect(name).toHaveAccessibleDescription(/Say what the picture should show/)
    expect(name).toBeInvalid()
    await user.type(name, 'cat')
    expect(name).not.toBeInvalid()
    await user.type(screen.getByRole('textbox', { name: 'Anything to add?' }), 'x'.repeat(301))
    await user.click(screen.getByRole('button', { name: 'Ask for picture' }))
    expect(screen.getByRole('textbox', { name: 'Anything to add?' })).toHaveAccessibleDescription(/Use at most 300 characters/)
    expect(mock.requests).toHaveLength(3)
  })

  it('says what happened when asking fails', async () => {
    server.use(askFails)
    const { user } = openApp('/requests')
    await user.type(await screen.findByRole('textbox', { name: 'What should it show?' }), 'cat')
    await user.click(screen.getByRole('button', { name: 'Ask for picture' }))
    expect(await screen.findByText('The server could not answer (503). Nothing was kept.')).toBeInTheDocument()
  })

  it('removes a request with an Undo window, and sends the removal when it closes', async () => {
    const { user } = openApp('/requests')
    await user.click(await screen.findByRole('button', { name: 'Remove unicorn' }))
    expect(await screen.findByText('Removed the request for “unicorn”.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove unicorn' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    expect(await screen.findByRole('button', { name: 'Remove unicorn' })).toBeInTheDocument()
    expect(mock.requests).toHaveLength(3)
  })

  it('puts a request back and says so when its removal does not go through', async () => {
    server.use(removeFails)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { user } = openApp('/requests', { user: { advanceTimers: vi.advanceTimersByTime } })
    await user.click(await screen.findByRole('button', { name: 'Remove unicorn' }))
    await vi.advanceTimersByTimeAsync(8000)
    expect(await screen.findByText(/“unicorn” is back: removing it did not go through\./)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove unicorn' })).toBeInTheDocument()
  })

  it('reads a long list a page at a time', async () => {
    mock.requests = Array.from({ length: 25 }, (_, i) => ({ ...initialRequests[0], id: 25 - i, name: `thing ${25 - i}` }))
    const { user } = openApp('/requests')
    const list = await screen.findByRole('list', { name: 'Requests, newest first' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(20)
    await user.click(screen.getByRole('button', { name: 'Show older requests' }))
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(25))
    expect(screen.getByText('That is every request.')).toBeInTheDocument()
  })

  it('says so when every request has its answer', async () => {
    mock.requests = initialRequests.filter(r => r.state === 'answered')
    openApp('/requests')
    expect(await screen.findByText('Every request listed has its answer.')).toBeInTheDocument()
  })

  it('says what to do when nothing has been asked', async () => {
    server.use(requestsEmpty)
    openApp('/requests')
    expect(await screen.findByText('Nothing asked for yet')).toBeInTheDocument()
    expect(screen.getByText('Nothing has been asked for yet.')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(requestsError)
    openApp('/requests')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
