import { describe, expect, it } from 'vite-plus/test'
import { http, HttpResponse } from 'msw'
import { facetsError, picturesEmpty, picturesError, picturesLaterPageError, picturesLong } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

describe('Library', () => {
  it('opens with the finding and every picture as a tile that opens it', async () => {
    openApp('/')
    expect(await screen.findByText('8 pictures in the library. 1 still to approve.')).toBeInTheDocument()
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    expect(within(grid).getAllByRole('link')).toHaveLength(8)
    expect(within(grid).getByRole('link', { name: 'cat, Approved' })).toHaveAttribute('href', '/pictures/1')
    expect(within(grid).getByRole('link', { name: 'banana, Not approved' })).toBeInTheDocument()
  })

  it('narrows by a search and keeps it in the URL', async () => {
    const { user, router } = openApp('/')
    await screen.findByRole('list', { name: 'Pictures' })
    await user.type(screen.getByRole('searchbox', { name: 'Search' }), 'ele{Enter}')
    await waitFor(() => expect(router.state.location.search).toBe('?q=ele'))
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    await waitFor(() => expect(within(grid).getAllByRole('link')).toHaveLength(1))
    expect(within(grid).getByRole('link', { name: 'elephant, Approved' })).toBeInTheDocument()
  })

  it('opens already narrowed from a link: the pictures waiting for approval', async () => {
    openApp('/?status=candidate')
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    await waitFor(() => expect(within(grid).getAllByRole('link')).toHaveLength(1))
    expect(within(grid).getByRole('link', { name: 'banana, Not approved' })).toBeInTheDocument()
  })

  it('narrows by look from the select', async () => {
    const { user, router } = openApp('/')
    await screen.findByRole('list', { name: 'Pictures' })
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Look' }), 'lucide')
    await waitFor(() => expect(router.state.location.search).toBe('?look=lucide'))
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Pictures' })).getAllByRole('link')).toHaveLength(1))
  })

  it('says what to do when nothing fits', async () => {
    server.use(picturesEmpty)
    openApp('/')
    expect(await screen.findByText('No pictures match')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(picturesError, facetsError)
    openApp('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })

  it('reads a long library a page at a time, and says when that is all of it', async () => {
    server.use(...picturesLong)
    const { user } = openApp('/')
    expect(await screen.findByText('130 pictures in the library. 26 still to approve.')).toBeInTheDocument()
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    expect(within(grid).getAllByRole('link')).toHaveLength(48)
    await user.click(screen.getByRole('button', { name: 'Show more pictures' }))
    await waitFor(() => expect(within(grid).getAllByRole('link')).toHaveLength(96))
    await user.click(screen.getByRole('button', { name: 'Show more pictures' }))
    await waitFor(() => expect(within(grid).getAllByRole('link')).toHaveLength(130))
    expect(screen.getByText('That is every picture that fits.')).toBeInTheDocument()
  })

  it('keeps what it has and offers Try again when a later page fails', async () => {
    server.use(picturesLaterPageError)
    const { user } = openApp('/')
    await user.click(await screen.findByRole('button', { name: 'Show more pictures' }))
    expect(await screen.findByRole('button', { name: /Try again/ })).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Pictures' })).getAllByRole('link')).toHaveLength(48)
  })
})

it('takes what a picture has from the address, and ignores an answer that is neither', async () => {
  const asked: URLSearchParams[] = []
  server.use(
    http.get('*/api/pictures', ({ request }) => {
      asked.push(new URL(request.url).searchParams)
      return HttpResponse.json({ items: [], next: null, total: null })
    }),
  )
  openApp('/?moving=yes&sound=perhaps')
  await screen.findByText('No pictures match')
  expect(asked.at(-1)?.get('moving')).toBe('yes')
  expect(asked.at(-1)?.get('sound')).toBeNull()
})
