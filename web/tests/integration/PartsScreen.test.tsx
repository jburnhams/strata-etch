import { HttpResponse, http } from 'msw'
import { fireEvent, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vite-plus/test'
import { paths } from '../../src/mocks/handlers'
import { moving } from '../../src/screens/PartsScreen'
import { openApp, screen } from '../utils/render'
import { mock, server } from '../utils/server'

const dot = (name: string) => screen.findByRole('button', { name: new RegExp(`^Pivot of ${name}`) })

describe('Moving parts', () => {
  it('shows the parts moving, a pivot on each that turns, and approves the set', async () => {
    const { user } = openApp('/pictures/1/parts')
    expect(await screen.findByRole('img', { name: 'The drawing, with its parts moving' })).toHaveAttribute(
      'src',
      expect.stringContaining('/api/tags/1/svg'),
    )
    expect(await dot('front wheel')).toHaveAttribute('cx', '20')
    expect(screen.getByRole('combobox', { name: 'How flag moves' })).toHaveValue('attached')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(mock.tags[0]!.status).toBe('approved'))
  })

  it('saves a pivot moved with the keys or dragged as a new set, and holds approval until then', async () => {
    const { user } = openApp('/pictures/1/parts')
    const wheel = await dot('front wheel')
    wheel.focus()
    await user.keyboard('{ArrowRight}{Shift>}{ArrowDown}{/Shift}x')
    expect(wheel).toHaveAttribute('cx', '20.3')
    expect(wheel).toHaveAttribute('cy', '51.2')
    expect(screen.getByRole('button', { name: 'Approve' })).toHaveAttribute('disabled')
    const stage = wheel.closest('svg')!
    stage.getBoundingClientRect = () => ({ left: 0, top: 0, width: 640, height: 640 }) as DOMRect
    fireEvent.pointerMove(wheel, { clientX: 100, clientY: 100 })
    expect(wheel).toHaveAttribute('cx', '20.3')
    fireEvent.pointerDown(wheel, { pointerId: 1 })
    fireEvent.pointerMove(wheel, { clientX: 320, clientY: 9000 })
    fireEvent.pointerUp(wheel)
    expect(wheel).toHaveAttribute('cx', '32')
    expect(wheel).toHaveAttribute('cy', '64')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(mock.tags).toHaveLength(2))
    expect(mock.tags[0]!.tags.parts[1]!.pivot).toEqual([32, 64])
    expect(mock.tags[0]!.source).toBe('person')
  })

  it('changes how a part moves, giving a turning one a pivot to drag, and rejects a set', async () => {
    const { user } = openApp('/pictures/1/parts')
    await user.selectOptions(await screen.findByRole('combobox', { name: 'How flag moves' }), 'hinge')
    expect(await dot('flag')).toHaveAttribute('cx', '32')
    await user.selectOptions(screen.getByRole('combobox', { name: 'How flag moves' }), 'attached')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(mock.tags[0]!.status).toBe('rejected'))
  })

  it('saves which way a wheel turns', async () => {
    const { user } = openApp('/pictures/1/parts')
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Which way front wheel turns' }), 'anticlockwise')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(mock.tags[0]!.tags.parts[1]!.turn).toBe('anticlockwise'))
  })

  it('gives a slider somewhere to go', () => {
    const part = mock.tags[0]!.tags.parts[2]!
    expect(moving(part, 'slider', [0, 0, 100, 50]).travel).toEqual([10, 0])
  })

  it('says when a picture has no tags, and when they cannot be read', async () => {
    openApp('/pictures/2/parts')
    expect(await screen.findByText('Not tagged yet')).toBeInTheDocument()
    server.use(http.get(`*${paths.tagSets}`, () => new HttpResponse(null, { status: 503 })))
    openApp('/pictures/3/parts')
    expect(await screen.findByRole('alert')).toHaveTextContent('503')
  })
})
