import { describe, expect, it } from 'vite-plus/test'
import { http, HttpResponse } from 'msw'
import { picturesLong } from '../../src/mocks/handlers'
import { modelMock } from '../../src/mocks/models/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

describe('Browse', () => {
  it('asks for the folded pictures, and searches everything under where you are', async () => {
    const asked: string[] = []
    server.events.on('request:start', ({ request }) => {
      const url = new URL(request.url)
      if (url.pathname.endsWith('/api/pictures')) asked.push(url.search)
    })
    const { user } = openApp('/browse?node=living&fold=48')
    await screen.findByRole('list', { name: 'Pictures' })
    expect(asked.at(-1)).toContain('node=living&fold=48')
    await user.type(screen.getByRole('searchbox', { name: 'Search here' }), 'cat{Enter}')
    await waitFor(() => expect(asked.at(-1)).toContain('fold=0'))
    server.events.removeAllListeners()
  })

  it('reads a long category a page at a time', async () => {
    server.use(...picturesLong)
    const { user } = openApp('/browse?node=living')
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    const first = within(grid).getAllByRole('link').length
    await user.click(screen.getByRole('button', { name: 'Show more pictures' }))
    await waitFor(() => expect(within(grid).getAllByRole('link').length).toBeGreaterThan(first))
  })

  it('browses the 3D models in the same tree', async () => {
    const { user, router } = openApp('/browse?node=living')
    await user.click(within(screen.getByRole('navigation', { name: 'What to browse' })).getByRole('link', { name: '3D models' }))
    await waitFor(() => expect(router.state.location.search).toBe('?show=models&node=living&fold=24'))
    const grid = await screen.findByRole('list', { name: 'Models' })
    const found = within(grid).getAllByRole('link')
    expect(found[0]).toHaveAttribute('href', expect.stringMatching(/^\/models\//))
    const approved = modelMock.models.filter(m => m.status === 'approved').length
    expect(screen.getByText(`${approved} models here.`)).toBeInTheDocument()
  })

  it('browses materials by their own families, leaving the other tree behind', async () => {
    const asked: string[] = []
    server.events.on('request:start', ({ request }) => {
      const url = new URL(request.url)
      if (url.pathname.endsWith('/api/materials') || url.pathname.endsWith('/api/browse')) asked.push(url.search)
    })
    const { user, router } = openApp('/browse?node=living')
    const tabs = screen.getByRole('navigation', { name: 'What to browse' })
    await user.click(within(tabs).getByRole('link', { name: 'Materials' }))
    await waitFor(() => expect(router.state.location.search).toBe('?show=materials&node=&fold=24'))
    await user.click(await screen.findByRole('link', { name: /Wood/ }))
    const grid = await screen.findByRole('list', { name: 'Materials' })
    expect(within(grid).getAllByRole('link')[0]).toHaveAttribute('href', expect.stringMatching(/^\/materials\//))
    await waitFor(() => expect(asked.at(-1)).toContain('node=wood&fold=24'))
    await user.click(within(tabs).getByRole('link', { name: '2D pictures' }))
    await waitFor(() => expect(router.state.location.search).toBe('?node=&fold=24'))
    server.events.removeAllListeners()
  })

  it('lists the approved sounds of a category, folded or searched', async () => {
    const asked: string[] = []
    server.events.on('request:start', ({ request }) => {
      const url = new URL(request.url)
      if (url.pathname.endsWith('/api/sounds')) asked.push(url.search)
    })
    const { user } = openApp('/browse?show=sounds&node=living')
    expect((await screen.findAllByRole('button', { name: /^Play / })).length).toBeGreaterThan(0)
    expect(asked.at(-1)).toContain('node=living&fold=24')
    expect(asked.at(-1)).toContain('status=approved')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Smallest category shown' }), '48')
    await waitFor(() => expect(asked.at(-1)).toContain('fold=48'))
    await user.type(screen.getByRole('searchbox', { name: 'Search here' }), 'zzzz')
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Play / })).not.toBeInTheDocument())
    expect(asked.at(-1)).toContain('fold=0')
    server.events.removeAllListeners()
  })

  it('says when the categories cannot be read', async () => {
    server.use(http.get('*/api/browse', () => HttpResponse.json({ detail: 'taxonomy is down' }, { status: 503 })))
    openApp('/browse')
    expect(await screen.findByText('The categories could not be read')).toBeInTheDocument()
  })

  it('walks from the whole library into a category, keeping where you are in the URL', async () => {
    const { user, router } = openApp('/browse')
    const categories = await screen.findByRole('list', { name: 'Categories' })
    await user.click(within(categories).getByRole('link', { name: /Living things/ }))
    await waitFor(() => expect(router.state.location.search).toBe('?node=living&fold=24'))
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    expect(within(grid).getAllByRole('link').length).toBeGreaterThan(0)
    expect(
      within(screen.getByRole('navigation', { name: 'Where you are' })).getByRole('link', { name: 'Living things' }),
    ).toBeInTheDocument()
  })
})
