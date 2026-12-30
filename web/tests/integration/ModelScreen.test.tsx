import { HttpResponse, http } from 'msw'
import { expectOneFilledButton } from 'strata-react/testing'
import { describe, expect, it, vi } from 'vite-plus/test'
import { choices, decisionFails, modelError, ofAProduct, productOf } from '../../src/mocks/models/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'
import { modelMock as mock } from '../../src/mocks/models/handlers'

// jsdom has no WebGL, so the viewer keeps the model's still here; the drawing itself is checked in Chromium by the visual suite.
describe('Model', () => {
  it('shows the model, how an app gets it and where it came from', async () => {
    openApp('/models/3')
    expect(await screen.findByRole('heading', { level: 1, name: 'cushion' })).toBeInTheDocument()
    expect(screen.getByText('An app that asks for “cushion” is given this one.')).toBeInTheDocument()
    await waitFor(() => expect(document.querySelector('img')).toHaveAttribute('src', '/api/models/3/still.png'))
    expect(screen.getByText('GET /api/v1/models/cushion/model.glb')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Download the GLB' })).toHaveAttribute('href', '/api/models/3/model.glb?detail=full')
    expect(screen.queryByRole('link', { name: /Compare with/ })).toBeNull()
    expect(screen.getByText('65 × 20 × 50 cm')).toBeInTheDocument()
    expect(screen.getByText('Kay Lousberg')).toBeInTheDocument()
    expect(screen.getByText('pillow')).toBeInTheDocument()
  })

  it('lists the faults the server found, and says nothing when there are none', async () => {
    const fault = { check: 'inside out', severity: 'fail' as const, message: 'Faces point inwards.' }
    const minor = { check: 'hidden', severity: 'warn' as const, message: 'Never seen.' }
    mock.models = mock.models.map(m => (m.id === 3 ? { ...m, health: [fault, minor] } : m))
    const bad = openApp('/models/3')
    expect(await screen.findByRole('region', { name: 'Faults found' })).toHaveTextContent('inside out: Faces point inwards.')
    bad.unmount()
    openApp('/models/4')
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Faults found' })).toBeNull()
  })

  it('marks what it does not know, a size that means nothing included', async () => {
    openApp('/models/4')
    const about = await screen.findByLabelText('About this model')
    const row = (term: string) => within(about).getByText(term).parentElement
    expect(row('Also called')).toHaveTextContent('–')
    expect(row('Width, height, depth')).toHaveTextContent('–')
  })

  it('says what the shop says of the real product, and nothing for a model of none', async () => {
    server.use(ofAProduct)
    const page = openApp('/models/3')
    const about = await screen.findByLabelText('About the real product')
    const row = (term: string) => within(about).getByText(term).parentElement
    expect(row('Weight')).toHaveTextContent(/0\.6\skg/)
    expect(row('Made of')).toHaveTextContent('Velvet, Feathers')
    expect(screen.getByText('Filled with feathers.')).toBeInTheDocument()
    page.unmount()
    server.resetHandlers()
    openApp('/models/4')
    expect(await screen.findByLabelText('About this model')).toBeInTheDocument()
    expect(screen.queryByLabelText('About the real product')).toBeNull()
  })

  it('marks what the shop did not say of a product', async () => {
    const bare = { brand: '', colour: '', width_m: null, mass_kg: null, materials: [], fabrics: [], finishes: [], points: [] }
    server.use(productOf(bare))
    openApp('/models/3')
    const about = await screen.findByLabelText('About the real product')
    const row = (term: string) => within(about).getByText(term).parentElement
    expect(row('Brand')).toHaveTextContent('–')
    expect(row('Wide, high, long')).toHaveTextContent('– ×')
    expect(row('Made of')).toHaveTextContent('–')
    expect(screen.queryByText('Filled with feathers.')).toBeNull()
  })

  it('gives a big thing its size in metres', async () => {
    mock.models = mock.models.map(m => (m.id === 3 ? { ...m, width: 4, height: 2.5, depth: 1 } : m))
    openApp('/models/3')
    expect(await screen.findByText('4 × 2.5 × 1 m')).toBeInTheDocument()
  })

  it('offers physics only for a model whose file has a body to move', { timeout: 30_000 }, async () => {
    mock.models = mock.models.map(m => (m.id === 3 ? { ...m, physics: true } : m))
    const plain = openApp('/models/1')
    await screen.findByRole('radio', { name: 'Flat' })
    expect(screen.queryByRole('radio', { name: 'Physics' })).not.toBeInTheDocument()
    plain.unmount()

    const { user } = openApp('/models/3')
    await user.click(await screen.findByRole('radio', { name: 'Physics' }))
    // The player takes the viewer's place once it has been fetched, so the look and its picture go too.
    await waitFor(() => expect(screen.queryByRole('radio', { name: 'Flat' })).not.toBeInTheDocument(), { timeout: 20_000 })
    expect(screen.queryByRole('link', { name: 'Download this picture' })).not.toBeInTheDocument()
    expect(await screen.findByText('Loading cushion…')).toBeInTheDocument()
  })

  it('asks for the file and what it is drawn from in the material and colour picked', async () => {
    const drawnFrom: string[] = []
    server.events.on('request:start', ({ request }) => {
      const url = new URL(request.url)
      if (url.pathname.endsWith('/viewed')) drawnFrom.push(url.search)
    })
    const { user } = openApp('/models/3')
    const file = () => screen.getByRole('link', { name: 'Download the GLB' })
    await user.selectOptions(await screen.findByRole('combobox', { name: 'seat colour' }), 'red')
    expect(file()).toHaveAttribute('href', '/api/models/3/model.glb?detail=full&colour.seat=%23d32f2f')
    await user.selectOptions(screen.getByRole('combobox', { name: 'legs material' }), 'steel')
    expect(screen.getByText(/GET .*material\.legs=steel/)).toBeInTheDocument()
    // Leather has a surface of its own, so the seat's colour is neither offered nor asked for.
    await user.selectOptions(screen.getByRole('combobox', { name: 'seat material' }), 'leather')
    expect(screen.queryByRole('combobox', { name: 'seat colour' })).toBeNull()
    expect(file()).toHaveAttribute('href', '/api/models/3/model.glb?detail=full&material.seat=leather&texture=512&material.legs=steel')
    expect(screen.getByText('A surface takes a few seconds the first time.')).toBeInTheDocument()
    await waitFor(() => expect(drawnFrom).toContain('?material.seat=leather&texture=512&material.legs=steel'))
    server.events.removeAllListeners()
  })

  it('picks for the whole of a model with no parts, without a surface the server cannot bake', async () => {
    const whole = { ...choices, parts: [{ id: '', colours: [{ name: 'red', value: '#d32f2f' }] }], bakes: false }
    server.use(http.get('*/api/models/:id/choices', () => HttpResponse.json(whole)))
    const { user } = openApp('/models/3')
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Material' }), 'leather')
    expect(screen.getByRole('option', { name: 'The material’s own' })).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: 'Colour' }), 'red')
    expect(screen.getByRole('link', { name: 'Download the GLB' })).toHaveAttribute(
      'href',
      '/api/models/3/model.glb?detail=full&material=leather&colour=%23d32f2f',
    )
  })

  it('offers no material where none is approved', async () => {
    server.use(http.get('*/api/models/:id/choices', () => HttpResponse.json({ ...choices, materials: [] })))
    openApp('/models/3')
    expect(await screen.findByRole('combobox', { name: 'seat colour' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: /material/ })).toBeNull()
  })

  it('draws it in the look chosen, and offers that picture', async () => {
    const { user } = openApp('/models/3')
    const picture = await screen.findByRole('link', { name: 'Download this picture' })
    expect(picture).toHaveAttribute('href', '/api/models/3/still.png')
    await user.click(screen.getByRole('radio', { name: 'Flat' }))
    expect(picture).toHaveAttribute('href', '/api/models/3/still.png?look=flat')
    expect(document.querySelector('img')).toHaveAttribute('src', '/api/models/3/still.png?look=flat')
    await user.click(screen.getByRole('radio', { name: 'Realistic' }))
    expect(picture).toHaveAttribute('href', '/api/models/3/still.png?look=realistic')
    expect(document.querySelector('img')).toHaveAttribute('src', '/api/models/3/still.png')
  })

  it('lists what the thing sounds like, and plays one when asked', async () => {
    // jsdom has no audio: only the noise is stood in for.
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
    const moo = { id: 5, action: 'pain', at: 0, clip: '', source: 'made for a test', licence: 'CC0-1.0' }
    const step = { ...moo, id: 6, action: 'walk', clip: 'Walk' } // one with a movement, which the viewer is given
    mock.models = mock.models.map(m => (m.id === 3 ? { ...m, sounds: [moo, step] } : m))
    const { user } = openApp('/models/3')
    await user.click(await screen.findByRole('button', { name: 'Play pain' }))
    expect((play.mock.contexts[0] as HTMLMediaElement).getAttribute('src')).toBe('/api/sounds/5.wav')
    expect(screen.getAllByText('made for a test, CC0-1.0')).toHaveLength(2)
    play.mockRestore()
  })

  it('gives a lighter copy of a model that has them', async () => {
    const { user } = openApp('/models/3')
    const take = await screen.findByRole('radiogroup', { name: 'Detail to take' })
    expect(screen.getByRole('link', { name: 'Download the GLB' })).toHaveAttribute('href', '/api/models/3/model.glb?detail=full')
    expect(screen.queryByRole('radiogroup', { name: 'Detail' })).toBeNull() // the view is always the medium copy
    await user.click(within(take).getByRole('radio', { name: 'Low' }))
    expect(screen.getByRole('link', { name: 'Download the GLB' })).toHaveAttribute('href', '/api/models/3/model.glb?detail=low')
    expect(screen.getByRole('link', { name: 'Download this picture' })).toHaveAttribute('href', '/api/models/3/still.png')
    expect(screen.getByRole('link', { name: 'OBJ' })).toHaveAttribute('href', '/api/models/3/export?format=obj&detail=low')
    expect(screen.getByRole('link', { name: 'Quake 2 player' })).toHaveAttribute(
      'href',
      '/api/models/3/export?format=md2&kind=player&detail=low',
    )
    expect(screen.getByText(/GET \/api\/v1\/models\/cushion\/model\.glb/)).toBeInTheDocument()
    expect(within(screen.getByLabelText('About this model')).getByText('Triangles').parentElement).toHaveTextContent(/\d/)
  })

  it('downloads a model without levels as it was made, whatever the address asks', async () => {
    openApp('/models/1?take=low')
    expect(await screen.findByRole('link', { name: 'Download the GLB' })).toHaveAttribute('href', '/api/models/1/model.glb?detail=full')
    expect(screen.queryByRole('radio', { name: 'Low' })).toBeNull()
  })

  it('approves one that waits', async () => {
    const { user } = openApp('/models/6')
    const approve = await screen.findByRole('button', { name: 'Approve' })
    expect(screen.getByRole('button', { name: 'Reject' })).toBeInTheDocument()
    expectOneFilledButton()
    await user.click(approve)
    expect(await screen.findByText('Approved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(approve).toBeInTheDocument() // the row does not change under the finger
    expect(mock.models.find(m => m.id === 6)?.status).toBe('approved')
    expect(await screen.findByText('It is approved, but another model is given for “tree”.')).toBeInTheDocument()
  })

  it('gives another model for a name, and the library agrees', async () => {
    const { user } = openApp('/models/5')
    await user.click(await screen.findByRole('button', { name: 'Use for its name' }))
    expect(await screen.findByText('An app that asks for “tree” is given this one.')).toBeInTheDocument()
    expect(mock.models.filter(m => m.preferred).map(m => m.id)).toEqual([5])
  })

  it('takes one out of use: back to waiting, then rejected, with both decisions kept', async () => {
    const { user } = openApp('/models/3')
    expect(screen.queryByRole('heading', { name: 'Decisions' })).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'Put back to waiting' }))
    await user.click(await screen.findByRole('button', { name: 'Reject' }, { timeout: 4000 }))
    expect(await screen.findByText('It was rejected, so no app is given it.')).toBeInTheDocument()
    const decided = within(screen.getByRole('region', { name: 'Decisions' })).getAllByRole('listitem')
    expect(decided.map(d => d.textContent?.split(',')[0])).toEqual(['Rejected', 'Waiting for a decision'])
    await user.click(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Models' }))
    expect(await screen.findByRole('link', { name: 'baguette, food' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /cushion/ })).toBeNull()
  })

  it('says why one was replaced, and can bring it back', async () => {
    openApp('/models/8')
    expect(await screen.findByText(/newer version, so this one is kept/)).toBeInTheDocument()
    expect(screen.getByText('Its pack has a newer version.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Bring this one back' })).toBeInTheDocument()
  })

  it('says a decision was not kept', async () => {
    server.use(decisionFails)
    const { user } = openApp('/models/3')
    await user.click(await screen.findByRole('button', { name: 'Put back to waiting' }))
    expect(await screen.findByText('The server could not answer (503). Nothing was changed.')).toBeInTheDocument()
  })

  it('says there is no such model, and when the server is down', async () => {
    openApp('/models/99').unmount()
    openApp('/models/99')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no model 99.')
    server.use(modelError)
    openApp('/models/1')
    expect(await screen.findByText(/could not answer \(503\)/)).toBeInTheDocument()
  })
})
