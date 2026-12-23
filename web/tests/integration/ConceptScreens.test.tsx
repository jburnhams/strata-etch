import { beforeEach, describe, expect, it } from 'vite-plus/test'
import { catPictures } from '../../src/mocks/fixtures'
import { conceptsEmpty, conceptsError, conceptsLong, conceptError, mock, preferFails } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

beforeEach(() => {
  mock.pictures.push(...catPictures.map(p => ({ ...p })))
})

const card = (name: RegExp) => screen.findByRole('listitem', { name })

describe('Concepts', () => {
  it('lists each concept once with what it holds, and opens it', async () => {
    const { user } = openApp('/concepts')
    const grid = await screen.findByRole('list', { name: 'Concepts' })
    expect(within(grid).getAllByRole('link')).toHaveLength(8)
    expect(within(grid).getByRole('link', { name: /^dog, 1\spicture$/ })).toBeInTheDocument()
    await user.click(within(grid).getByRole('link', { name: /^cat, 3\spictures, 1 to approve$/ }))
    expect(await screen.findByRole('heading', { name: 'cat' })).toBeInTheDocument()
  })

  it.each([
    ['several', ['cat, 3 pictures, 1 to approve']],
    ['gaps', ['cat, 3 pictures, 1 to approve']],
    ['waiting', ['banana, 1 picture, 1 to approve', 'cat, 3 pictures, 1 to approve']],
  ])('narrows to %s from the URL', async (show, names) => {
    mock.variants[1] = ['cut', ['whole', 'sliced']]
    openApp(`/concepts?show=${show}`)
    const grid = await screen.findByRole('list', { name: 'Concepts' })
    expect(
      within(grid)
        .getAllByRole('link')
        .map(a => a.getAttribute('aria-label')?.replaceAll('\u00a0', ' ')),
    ).toEqual(names)
  })

  it('pages, says when nothing fits, and says when the server is down', async () => {
    server.use(conceptsLong)
    const { user, unmount } = openApp('/concepts')
    await user.click(await screen.findByRole('button', { name: 'Show more concepts' }))
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Concepts' })).getAllByRole('link')).toHaveLength(96))
    unmount()
    server.use(conceptsEmpty)
    const second = openApp('/concepts?q=zzz')
    expect(await screen.findByText('No concepts match')).toBeInTheDocument()
    second.unmount()
    server.use(conceptsError)
    openApp('/concepts')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })

  it('shows a concept that has no picture without an image', async () => {
    const { conceptPage, paths } = await import('../../src/mocks/handlers')
    const { http, HttpResponse } = await import('msw')
    server.use(
      http.get(`*${paths.concepts}`, ({ request }) => {
        const page = conceptPage(request.url, mock.pictures)
        return HttpResponse.json({ ...page, items: [{ ...page.items[0], pictures: 0, approved: 0, waiting: 0, picture_id: null }] })
      }),
    )
    openApp('/concepts')
    const tile = await screen.findByRole('link', { name: /^apple, 0\spictures$/ })
    expect(tile.querySelector('img')).toBeNull()
  })
})

describe('Concept', () => {
  it('shows every picture together and which one an app gets', async () => {
    mock.also[1] = ['kitty']
    openApp('/concepts/1')
    expect(await screen.findByText('3 pictures. An app that asks for no look or tag gets #1.')).toBeInTheDocument()
    expect(screen.getByText('also called kitty')).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Pictures' })).getAllByRole('listitem')).toHaveLength(3)
    expect(within(await card(/^#1,/)).getByText('Approved · Used by default')).toBeInTheDocument()
    expect(within(await card(/^#102,/)).getByText('Not approved')).toBeInTheDocument()
  })

  it('shows each variant with its picture, the one waiting, or that there is none', async () => {
    mock.variants[1] = ['view', ['side-view', 'front-view', 'back-view']]
    mock.pictures = mock.pictures.map(p => (p.id === 102 ? { ...p, picture_tags: ['front-view'] } : p))
    openApp('/concepts/1')
    const list = await screen.findByRole('list', { name: 'Variants' })
    expect(
      within(list)
        .getAllByRole('listitem')
        .map(li => li.textContent),
    ).toEqual(['viewside view#101', 'viewfront view#102 to approve', 'viewback viewNo picture yet'])
  })

  it('makes a picture the preferred one', async () => {
    const { user } = openApp('/concepts/1')
    await user.click(await screen.findByRole('button', { name: 'Prefer #101' }))
    expect(await screen.findByText('3 pictures. An app that asks for no look or tag gets #101.')).toBeInTheDocument()
    expect(within(await card(/^#101,/)).getByText('Approved · Preferred')).toBeInTheDocument()
  })

  it('approves a candidate in place', async () => {
    const { user } = openApp('/concepts/1')
    await user.click(await screen.findByRole('button', { name: 'Approve #102' }))
    expect(await screen.findByRole('button', { name: 'Prefer #102' })).toBeInTheDocument()
  })

  it('saves tags, and says why one is refused', async () => {
    const { user } = openApp('/concepts/1')
    const field = await screen.findByRole('textbox', { name: 'Tags for #1' })
    expect(screen.queryByRole('button', { name: 'Save tags for #1' })).toBeNull()
    await user.type(field, 'no/slash')
    await user.click(screen.getByRole('button', { name: 'Save tags for #1' }))
    expect(await screen.findByText(/A tag is letters, digits and hyphens/)).toBeInTheDocument()
    await user.clear(field)
    await user.type(field, 'Sitting, front view{Enter}')
    await waitFor(() => expect(mock.pictures[0].picture_tags).toEqual(['front-view', 'sitting']))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Tags for #1' })).toHaveValue('front-view, sitting'))
  })

  it('says when another approved picture already has the tags', async () => {
    const twin = { ...mock.pictures[0], id: 901, status: 'approved' as const, picture_tags: ['sitting'] }
    mock.pictures = [...mock.pictures, twin]
    const { user } = openApp('/concepts/1')
    await user.type(await screen.findByRole('textbox', { name: 'Tags for #1' }), 'sitting{Enter}')
    expect(await screen.findByText(/Picture 901 is already the approved/)).toBeInTheDocument()
  })

  it('says when a choice was not saved', async () => {
    server.use(preferFails)
    const { user } = openApp('/concepts/1')
    await user.click(await screen.findByRole('button', { name: 'Prefer #101' }))
    expect(await screen.findByText(/could not answer/)).toBeInTheDocument()
  })

  it('says when nothing is approved, when there is no such concept, and when the server is down', async () => {
    const first = openApp('/concepts/5')
    expect(await screen.findByText('1 picture. None is approved, so an app asking for it gets nothing.')).toBeInTheDocument()
    first.unmount()
    const second = openApp('/concepts/99')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no concept 99.')
    second.unmount()
    server.use(conceptError)
    openApp('/concepts/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('503')
  })

  it('is reached from one of its pictures', async () => {
    const { user } = openApp('/pictures/1')
    await user.click(await screen.findByRole('link', { name: 'All pictures of cat' }))
    expect(await screen.findByRole('list', { name: 'Pictures' })).toBeInTheDocument()
  })
})
