import { delay, http, HttpResponse } from 'msw'
import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vite-plus/test'
import { expectOneFilledButton } from 'strata-react/testing'
import { longLibrary } from '../../src/mocks/fixtures'
import { mock, picturePage, rejectFails } from '../../src/mocks/handlers'
import { server } from '../utils/server'
import { openApp as renderApp } from '../utils/render'

/** Three waiting pictures, so there is always a next one. */
function queueOfThree() {
  mock.pictures.forEach((p, i) => (p.status = i < 3 ? 'candidate' : 'approved'))
  return mock.pictures.slice(0, 3)
}
const shown = (name: string) => screen.findByRole('img', { name })
const statusOf = (id: number) => mock.pictures.find(p => p.id === id)?.status

describe('Review screen', () => {
  it('approves, moves on at once, and sends the request with the next decision', async () => {
    const [first, second, third] = queueOfThree()
    const { user } = renderApp('/review')
    await shown(first.name)
    expectOneFilledButton()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await shown(second.name)
    expect(statusOf(first.id)).toBe('candidate') // still undoable
    const leaving = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(leaving)
    expect(leaving.defaultPrevented).toBe(true) // closing the tab now would lose it
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await shown(third.name)
    await waitFor(() => expect(statusOf(first.id)).toBe('approved'))
    expect(statusOf(second.id)).toBe('candidate')
    await user.keyboard('u') // leaving the screen would send it, into the next test's mock
  })

  it('undoes, takes the reason with a rejection, and works from the keyboard', async () => {
    const [first, second] = queueOfThree()
    const { user } = renderApp('/review')
    await shown(first.name)
    await user.keyboard('a')
    await shown(second.name)
    await user.keyboard('u')
    await shown(first.name)
    await user.selectOptions(screen.getByRole('combobox', { name: 'Reason, if rejecting' }), 'looks_wrong')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await shown(second.name)
    await user.keyboard('s')
    await user.keyboard('a')
    await waitFor(() => expect(statusOf(first.id)).toBe('rejected'))
    expect(mock.decisions[first.id].at(-1)?.reason).toBe('looks_wrong')
    await user.keyboard('u')
  })

  it('shows the structured brief ahead of the decision fields', async () => {
    const [first] = queueOfThree()
    mock.specs[first.id] = {
      kind: 'illustration',
      alt: 'A ripe banana',
      elements: [],
      relations: ['stem joins the fruit', 'tip points down'],
      labels: [],
      forbidden: [],
      first_scene: '',
      canvas: {},
    }
    renderApp('/review')
    const relations = await screen.findByText(/stem joins the fruit/)
    expect(relations).toHaveTextContent('tip points down')
    const reason = screen.getByRole('combobox', { name: 'Reason, if rejecting' })
    expect(relations.compareDocumentPosition(reason) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('brings a picture back when the server refuses', async () => {
    const [first] = queueOfThree()
    server.use(rejectFails)
    const { user } = renderApp('/review')
    await shown(first.name)
    await user.keyboard('r')
    await user.keyboard('a') // commits the rejection
    expect(await screen.findByText(new RegExp(`${first.name} is back in the queue`))).toBeInTheDocument()
    await shown(first.name)
    await user.keyboard('u')
  })

  it('keeps the typed note, and goes through skipped pictures again', async () => {
    const three = queueOfThree()
    const { user } = renderApp('/review')
    await shown(three[0].name)
    await user.type(screen.getByRole('textbox', { name: 'In your own words (optional)' }), 'no tail')
    expect(screen.getByRole('textbox', { name: 'In your own words (optional)' })).toHaveValue('no tail')
    screen.getByRole('textbox', { name: 'In your own words (optional)' }).blur()
    for (const p of three) {
      await shown(p.name)
      await user.keyboard('s')
    }
    await user.click(await screen.findByRole('button', { name: 'Go through them again' }))
    await shown(three[0].name)
  })

  it('fetches the next page of the queue before it runs out, and shows how a picture was drawn', async () => {
    mock.pictures = longLibrary.slice(0, 26).map(p => ({ ...p, status: 'candidate' }))
    const drawn = mock.pictures[0]
    mock.drawings[drawn.id] = { job_id: 7, author_model: 'a', judge_model: 'j', cost_usd: 0, agent_run_id: null, agent_run_url: '' }
    const { user } = renderApp('/review')
    expect(await screen.findByRole('heading', { name: 'How it was drawn' })).toBeInTheDocument()
    for (const p of mock.pictures.slice(0, 25)) {
      await shown(p.name)
      await user.keyboard('s')
    }
    await shown(mock.pictures[25].name)
  })

  it('waits for the next page when the person gets ahead of it', async () => {
    mock.pictures = longLibrary.slice(0, 26).map(p => ({ ...p, status: 'candidate' }))
    server.use(
      http.get('*/api/pictures', ({ request }) =>
        new URL(request.url).searchParams.has('after') ? delay('infinite') : HttpResponse.json(picturePage(request.url, mock.pictures)),
      ),
    )
    const { user } = renderApp('/review')
    for (const p of mock.pictures.slice(0, 24)) {
      await shown(p.name)
      await user.keyboard('s')
    }
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByText('All decided')).not.toBeInTheDocument()
  })

  it('says when nothing is waiting', async () => {
    mock.pictures.forEach(p => (p.status = 'approved'))
    renderApp('/review?kind=pictures')
    expect(await screen.findByText('All decided')).toBeInTheDocument()
  })
})

describe('Review of everything else', () => {
  it('opens on the first kind with something waiting, and decides it', async () => {
    mock.pictures.forEach(p => (p.status = 'approved'))
    const tags = mock.tags.find(t => t.status === 'candidate')!
    const { user } = renderApp('/review')
    await shown(`Parts of picture ${tags.picture_id}`)
    expectOneFilledButton()
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await screen.findByText('All decided')
    await user.keyboard('u')
    await shown(`Parts of picture ${tags.picture_id}`)
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await user.click(screen.getByRole('radio', { name: /^Pictures/ }))
    await waitFor(() => expect(tags.status).toBe('approved'))
  })
})

/** One thing of `kind` waiting, shown as `preview`, and what was sent about it. */
function onlyWaiting(kind: string, preview: string, src: string) {
  const sent: unknown[] = []
  server.use(
    http.get('*/api/review', () => HttpResponse.json([{ kind, label: 'Waiting', waiting: 1 }])),
    http.get('*/api/review/:kind', () =>
      HttpResponse.json({
        items: [{ id: 7, title: 'cow: moo', detail: 'a recording', preview, src, link: '/sounds/7' }],
        next: null,
        total: null,
      }),
    ),
    http.post('*/api/review/:kind/:id', async ({ request }) => {
      sent.push(await request.json())
      return new HttpResponse(null, { status: 204 })
    }),
  )
  return sent
}

describe('Review of sounds and models', () => {
  it('takes a reason and a note with a rejected sound, and skips', async () => {
    const sent = onlyWaiting('sounds', 'audio', '/api/sounds/7.wav')
    const { user } = renderApp('/review')
    await screen.findByRole('heading', { name: 'cow: moo' })
    await user.keyboard('a')
    await user.keyboard('u')
    await user.keyboard('r')
    await user.keyboard('u')
    await user.keyboard('s')
    await user.click(await screen.findByRole('button', { name: 'Go through them again' }))
    await user.selectOptions(screen.getByLabelText('Reason, if rejecting'), screen.getAllByRole('option')[1]!)
    await user.type(screen.getByLabelText('In your own words (optional)'), 'too quiet')
    await user.keyboard('{Tab}')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await screen.findByText('All decided')
    await user.click(screen.getByRole('radio', { name: /^Waiting/ }))
    window.dispatchEvent(new Event('beforeunload', { cancelable: true }))
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    await user.keyboard('u')
    expect(sent).toHaveLength(0)
  })

  it('sends the reason and the note with a rejection', { timeout: 20_000 }, async () => {
    const sent = onlyWaiting('sounds', 'audio', '/api/sounds/7.wav')
    const { user } = renderApp('/review')
    await screen.findByRole('heading', { name: 'cow: moo' })
    const reason = screen.getAllByRole<HTMLOptionElement>('option')[1]!
    await user.selectOptions(screen.getByLabelText('Reason, if rejecting'), reason)
    await user.type(screen.getByLabelText('In your own words (optional)'), 'too quiet')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await screen.findByText('All decided')
    // the Undo window closes on its own
    await waitFor(() => expect(sent).toEqual([{ action: 'reject', reason: reason.value, note: 'too quiet' }]), { timeout: 12_000 })
  })

  it('shows a model, and says when a decision did not arrive', async () => {
    onlyWaiting('models', 'model', '/api/models/7/model.glb')
    server.use(http.post('*/api/review/:kind/:id', () => new HttpResponse(null, { status: 503 })))
    const { user } = renderApp('/review?kind=models')
    await screen.findByRole('heading', { name: 'cow: moo' })
    // The same choice of look as the model's own page.
    await user.click(screen.getByRole('radio', { name: 'Toon' }))
    expect(screen.getByRole('radio', { name: 'Toon' })).toBeChecked()
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Or draw it as' }), screen.getAllByRole('option')[1]!)
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await screen.findByText('All decided')
    const leaving = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(leaving)
    expect(leaving.defaultPrevented).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await screen.findByRole('heading', { name: 'cow: moo' })
  })

  it('shows a material sample block and links Everything about it to /materials/:id', async () => {
    server.use(
      http.get('*/api/review', () => HttpResponse.json([{ kind: 'materials', label: 'Materials', waiting: 1 }])),
      http.get('*/api/review/:kind', () =>
        HttpResponse.json({
          items: [
            {
              id: 3,
              title: 'asphalt',
              detail: 'stone: #3b3d40, metal 0, roughness 0.92, textured.',
              preview: 'material',
              src: '/api/materials/3/swatch.glb',
              link: '/materials/3',
            },
          ],
          next: null,
          total: null,
        }),
      ),
    )
    const { user, router } = renderApp('/review?kind=materials')
    await screen.findByRole('heading', { name: 'asphalt' })
    await user.click(screen.getByRole('radio', { name: 'Toon' }))
    expect(screen.getByRole('radio', { name: 'Toon' })).toBeChecked()
    await user.click(screen.getByRole('link', { name: 'Everything about it' }))
    expect(router.state.location.pathname).toBe('/materials/3')
  })
})

describe('A long queue', () => {
  it('asks for the next page, and waits for it when the first is used up', async () => {
    const item = (id: number) => ({ id, title: `bell ${id}`, detail: '', preview: 'image', src: '/x.svg', link: '/' })
    server.use(
      http.get('*/api/review', () => HttpResponse.json([{ kind: 'parts', label: 'Parts', waiting: 0 }])),
      http.get('*/api/review/:kind', async ({ request }) => {
        const after = new URL(request.url).searchParams.get('after')
        if (after) await delay(50)
        return HttpResponse.json({ items: [item(after ? 2 : 1)], next: after ? null : '1', total: null })
      }),
    )
    const { user } = renderApp('/review')
    await screen.findByRole('heading', { name: 'bell 1' })
    expect(screen.getByText('Nothing is waiting.')).toBeInTheDocument()
    await user.keyboard('s')
    await screen.findByRole('heading', { name: 'bell 2' })
  })
})

it('says of an earlier decision that it did not arrive, while the last can still be undone', async () => {
  const item = (id: number) => ({ id, title: `bell ${id}`, detail: '', preview: 'image', src: '/x.svg', link: '/' })
  server.use(
    http.get('*/api/review', () => HttpResponse.json([{ kind: 'parts', label: 'Parts', waiting: 3 }])),
    http.get('*/api/review/:kind', () => HttpResponse.json({ items: [1, 2, 3].map(item), next: null, total: null })),
    http.post('*/api/review/:kind/:id', () => new HttpResponse(null, { status: 503 })),
  )
  const { user } = renderApp('/review')
  await screen.findByRole('heading', { name: 'bell 1' })
  await user.click(screen.getByRole('button', { name: 'Approve' }))
  await screen.findByRole('heading', { name: 'bell 2' })
  await user.click(screen.getByRole('button', { name: 'Approve' }))
  await waitFor(() => expect(screen.getAllByRole('alert').some(a => a.textContent?.includes('bell 1 is back'))).toBe(true))
  await user.keyboard('u')
})
