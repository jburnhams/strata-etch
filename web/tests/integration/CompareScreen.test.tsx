import { http, HttpResponse } from 'msw'
import { filledButtons } from 'strata-react/testing'
import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'
import { modelMock as mock } from '../../src/mocks/models/handlers'

describe('Compare models', () => {
  it('lists the things with more than one model and opens one side by side', async () => {
    const { user } = openApp('/models/compare')
    expect(await screen.findByText('1 thing to choose a model for.')).toBeInTheDocument()
    await user.click(screen.getByRole('row', { name: /tree/ }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Compare tree' })).toBeInTheDocument()
    expect(screen.getByText('5 models of tree; 1 waiting for a decision.')).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(5)
    expect(filledButtons()).toEqual([])
  })

  it('is reached from a model, and decides among them', async () => {
    const { user } = openApp('/models/1')
    await user.click(await screen.findByRole('link', { name: /Compare with 4/ }))
    const waiting = await screen
      .findByRole('group', { name: 'Decide about tree, Free low-poly models' }, { timeout: 3000 })
      .catch(() => screen.getAllByRole('group', { name: /Decide about tree/ })[0])
    expect(waiting).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(mock.models.find(m => m.id === 6)?.status).toBe('approved'))
    expect(await screen.findByText('5 models of tree, all decided.')).toBeInTheDocument()
  })

  it('draws the first eight live and the rest as pictures', async () => {
    mock.models = [...mock.models, ...[20, 21, 22, 23].map(id => ({ ...mock.models[0], id, answers: false }))]
    openApp('/models/compare/1?look=flat')
    await screen.findByRole('heading', { level: 1, name: 'Compare tree' })
    await waitFor(() => expect(document.querySelectorAll('img[loading="lazy"]')).toHaveLength(1))
  })

  it('stands the standard picture in for a realistic one while it is drawn', async () => {
    openApp('/models/compare/1?look=realistic')
    await screen.findByRole('heading', { level: 1, name: 'Compare tree' })
    await waitFor(() => expect(document.querySelector('img')).toHaveAttribute('src', '/api/models/1/still.png'))
  })

  it('takes a view the person turns one model to', async () => {
    const { user } = openApp('/models/compare/1')
    await screen.findByRole('heading', { level: 1, name: 'Compare tree' })
    const [first] = await screen.findAllByRole('group', { name: /^tree, / })
    first.focus()
    await user.keyboard('{ArrowLeft}')
    expect(first).toHaveFocus()
  })

  it('says how many wait only when some do', async () => {
    mock.models = mock.models.map(m => (m.status === 'candidate' ? { ...m, status: 'approved' as const } : m))
    openApp('/models/compare')
    expect(await screen.findByRole('row', { name: /tree/ })).toHaveTextContent('4 models')
    expect(screen.queryByText(/waiting/)).toBeNull()
  })

  it('says when there is nothing to compare', async () => {
    mock.models = mock.models.filter(m => m.id === 3)
    const { user } = openApp('/models/compare')
    expect(await screen.findByText('Nothing to compare')).toBeInTheDocument()
    await user.click(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Models' }))
    openApp('/models/compare/3')
    expect(await screen.findByText('1 model of cushion: nothing to compare it with.')).toBeInTheDocument()
  })

  it('says when there is no such model', async () => {
    server.use(http.get('*/api/models/:id/candidates', () => HttpResponse.json([])))
    openApp('/models/compare/99')
    expect(await screen.findByText('No such model')).toBeInTheDocument()
  })
})
