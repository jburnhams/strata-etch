import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { lookList, renderTooBig } from '../../src/mocks/looks'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

const pictures = () => [...document.querySelectorAll('img')].map(i => i.getAttribute('src'))

describe('Looks', () => {
  it('shows one look large with its words and credit, and every look on the chosen scene', async () => {
    const { user } = openApp('/looks')
    expect(await screen.findByRole('heading', { level: 2, name: 'Lamplit' })).toBeInTheDocument()
    expect(screen.getByText('Our own.')).toBeInTheDocument()
    await waitFor(() => expect(pictures()).toContain('/api/v1/scenes/shop/still.png?look=lamplit&size=1024'))
    await user.click(screen.getByRole('link', { name: 'Pencil' }))
    expect(await screen.findByRole('heading', { level: 2, name: 'Pencil' })).toBeInTheDocument()
    expect(screen.getByText(/By Ada Example, MIT/)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'The yard' }))
    expect(await screen.findByText(/does not have them: bicycle\./)).toBeInTheDocument()
    await waitFor(() => expect(pictures()).toContain('/api/v1/scenes/yard/still.png?look=pencil&size=256'))
  })

  it('waits for a picture that is being drawn, and says why when it cannot be', async () => {
    let asked = 0
    let small = 0
    server.use(
      http.get('*/api/v1/scenes/:name/still.png', ({ request }) => {
        if (request.url.includes('size=256'))
          return ++small > 4
            ? HttpResponse.json({ detail: 'This could not be drawn: no card.' }, { status: 400 })
            : HttpResponse.json({ state: 'queued', job: 2 }, { status: 202 })
        return ++asked > 1 ? new HttpResponse('png') : HttpResponse.json({ state: 'queued', job: 1 }, { status: 202 })
      }),
    )
    openApp('/looks')
    // jsdom has no WebGPU: the large one says so, and keeps the server's picture once that is drawn.
    expect(await screen.findByText('This browser cannot draw Lamplit live.')).toBeInTheDocument()
    await waitFor(() => expect(pictures()).toContain('/api/v1/scenes/shop/still.png?look=lamplit&size=1024'), { timeout: 5000 })
    expect((await screen.findAllByText('Drawing…')).length).toBeGreaterThan(0)
    expect((await screen.findAllByText(/no card/, {}, { timeout: 5000 })).length).toBeGreaterThan(0)
    // None still waiting, or one asks again as this test ends and the next test counts it.
    await waitFor(() => expect(screen.queryByText('Drawing…')).not.toBeInTheDocument(), { timeout: 5000 })
  })
})

describe('A browser with WebGPU', () => {
  it('asks the server for no still, and says so where a picture cannot be drawn live', async () => {
    // An adapter and no device: the page chooses to draw live, and drawing fails. jsdom cannot draw, so frames
    // are checked on a real card, not here.
    Object.defineProperty(navigator, 'gpu', { configurable: true, value: { requestAdapter: () => Promise.resolve({}) } })
    const stills: string[] = []
    server.events.on('request:start', ({ request }) => {
      if (request.url.includes('still.png')) stills.push(request.url)
    })
    try {
      openApp('/looks')
      expect(await screen.findByRole('link', { name: 'Pencil' })).toBeInTheDocument()
      expect((await screen.findAllByText('No picture', {}, { timeout: 5000 })).length).toBeGreaterThan(0)
      expect(stills).toEqual([])
      expect(pictures().filter(src => src?.includes('still.png'))).toEqual([])
    } finally {
      Reflect.deleteProperty(navigator, 'gpu')
      server.events.removeAllListeners()
    }
  })

  it('takes the server’s pictures when asking for the adapter fails', async () => {
    Object.defineProperty(navigator, 'gpu', { configurable: true, value: { requestAdapter: () => Promise.reject(new Error('lost')) } })
    try {
      openApp('/looks')
      await waitFor(() => expect(pictures()).toContain('/api/v1/scenes/shop/still.png?look=lamplit&size=1024'), { timeout: 5000 })
    } finally {
      Reflect.deleteProperty(navigator, 'gpu')
    }
  })
})

describe('Model in a drawn look', () => {
  it('draws it, renders it on request and offers the render', async () => {
    const { user } = openApp('/models/3')
    await user.selectOptions(
      await screen.findByRole('combobox', { name: 'Or draw it as' }),
      await screen.findByRole('option', { name: 'Pencil' }),
    )
    expect(await screen.findByText('This browser cannot draw cushion, Pencil live.')).toBeInTheDocument()
    await waitFor(() => expect(pictures()).toContain('/api/models/3/still.png?look=pencil&ground=true'))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Size' }), '4096')
    await user.click(screen.getByRole('button', { name: 'Render' }))
    const link = await screen.findByRole('link', { name: 'Download the render' }, { timeout: 5000 })
    expect(link).toHaveAttribute('href', '/api/models/3/render.png?look=pencil&size=4096')
    // Picking another size leaves the finished render there until it is asked for.
    await user.selectOptions(screen.getByRole('combobox', { name: 'Size' }), '1024')
    expect(screen.getByRole('link', { name: 'Download the render' })).toHaveAttribute(
      'href',
      '/api/models/3/render.png?look=pencil&size=4096',
    )
    await user.selectOptions(screen.getByRole('combobox', { name: 'Or draw it as' }), '')
    expect(await screen.findByRole('link', { name: 'Download this picture' })).toBeInTheDocument()
  })

  it('says why a render failed and offers the next size down', async () => {
    server.use(renderTooBig)
    const { user } = openApp('/models/3?look=lamplit')
    expect(await screen.findByText(/did not have room for 2048/, {}, { timeout: 4000 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try 1024 pixels' }))
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Size' })).toHaveValue('1024'))
  })
})

describe('What the server refuses', () => {
  it('says why a render was not taken', async () => {
    server.use(http.post('*/api/models/:id/render', () => HttpResponse.json({ detail: 'Too many are waiting.' }, { status: 400 })))
    const { user } = openApp('/models/3?look=lamplit')
    await user.click(await screen.findByRole('button', { name: 'Render' }))
    expect(await screen.findByText(/Too many are waiting/)).toBeInTheDocument()
  })

  it('says so when a picture fails without a reason, on a scene it was not told of', async () => {
    server.use(http.get('*/api/v1/scenes/:name/still.png', () => new HttpResponse('broken', { status: 500 })))
    openApp('/looks?scene=moon')
    expect((await screen.findAllByText(/could not be had \(500\)/, {}, { timeout: 10_000 })).length).toBeGreaterThan(0)
  })
})

it('shows the first look when the list has no lamplit one', async () => {
  server.use(http.get('*/api/v1/looks', () => HttpResponse.json({ ...lookList, collections: lookList.collections.slice(1) })))
  openApp('/looks')
  expect(await screen.findByRole('heading', { level: 2, name: 'Pencil' })).toBeInTheDocument()
})

it('says when a render is being drawn, and does not take another ask of that size meanwhile', async () => {
  server.use(http.get('*/api/models/:id/render', () => HttpResponse.json({ state: 'working', size: 2048, reason: '', smaller: null })))
  openApp('/models/3?look=lamplit')
  expect(await screen.findByText('Drawing…', { selector: '[role=status]' }, { timeout: 4000 })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Render' })).toBeDisabled()
})
