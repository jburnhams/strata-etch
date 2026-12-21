import { describe, expect, it } from 'vite-plus/test'
import { approveFails, decisionsError, pictureError, rejectFails, unapproveFails } from '../../src/mocks/handlers'
import { openApp, screen } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Picture', () => {
  it('shows the picture, where it came from and the decision as it stands', async () => {
    openApp('/pictures/1')
    expect(await screen.findByRole('heading', { level: 1, name: 'cat' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'cat' })).toHaveAttribute('src', expect.stringContaining('/api/pictures/1/png?size=512'))
    expect(screen.getByText('Approved: imported with the library, no decision made here yet.')).toBeInTheDocument()
    expect(screen.getByText('Apache-2.0')).toBeInTheDocument()
    expect(screen.getByText('Noto colour emoji', { selector: 'dd *, dd' })).toBeInTheDocument()
  })

  it('unapproves an approved picture, and the library follows', async () => {
    const { user } = openApp('/pictures/1')
    await user.click(await screen.findByRole('button', { name: 'Unapprove' }))
    expect(await screen.findByText('Unapproved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.pictures[0].status).toBe('candidate')
  })

  it('approves a picture that waits, and says when', async () => {
    const { user } = openApp('/pictures/5')
    expect(await screen.findByText(/^Not approved: imported/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Approved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('approved')
  })

  it('says what happened when the decision does not go through', async () => {
    server.use(approveFails)
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('The server could not answer (503). The decision was not saved.')).toBeInTheDocument()
  })

  it('says so when there is no such picture', async () => {
    openApp('/pictures/99')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no picture 99.')
  })

  it('says the server could not answer', async () => {
    server.use(pictureError)
    openApp('/pictures/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })

  it('shows a structured brief and every kind of region', async () => {
    mock.specs[5] = {
      kind: 'map',
      alt: 'UK country map',
      elements: [{ shape: 'outline' }],
      relations: ['Wales borders England'],
      labels: ['Wales'],
      forbidden: [],
      canvas: { width: 640, height: 480 },
    }
    mock.regions[5] = [
      {
        id: 'wales',
        label: 'Wales',
        shape: 'polygon',
        points: [
          [0.1, 0.1],
          [0.2, 0.3],
          [0.3, 0.2],
        ],
        x0: null,
        y0: null,
        x1: null,
        y1: null,
        x: null,
        y: null,
        r: null,
      },
      { id: 'border', label: 'Border', shape: 'rect', points: null, x0: 0.1, y0: 0.2, x1: 0.4, y1: 0.7, x: null, y: null, r: null },
      { id: 'hub', label: 'Hub', shape: 'circle', points: null, x0: null, y0: null, x1: null, y1: null, x: 0.4, y: 0.3, r: 0.05 },
    ]
    openApp('/pictures/5')
    expect(await screen.findByText('UK country map')).toBeInTheDocument()
    expect(screen.getByText(/Wales: 3 polygon points/)).toBeInTheDocument()
    expect(screen.getByText('Border: rect 0.1,0.2 to 0.4,0.7')).toBeInTheDocument()
    expect(screen.getByText('Hub: circle at 0.4,0.3, radius 0.05')).toBeInTheDocument()
    expect(screen.getByText('Wales borders England')).toBeInTheDocument()
    expect(await screen.findByText('No recorded decisions')).toBeInTheDocument()
  })

  it('rejects a pending candidate with a bounded note', async () => {
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.type(screen.getByLabelText(/Reason for rejection/), 'Label overlap')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText('Label overlap')).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('rejected')
    expect(mock.decisions[5]?.at(-1)).toMatchObject({ actor: 'operator', note: 'Label overlap' })
  })

  it('does not lose a candidate when rejection fails', async () => {
    server.use(rejectFails)
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText('The server could not answer (503). The picture was not rejected.')).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('candidate')
  })

  it('offers an explicit reopen for a rejected picture', async () => {
    mock.pictures[4].status = 'rejected'
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reopen for review' }))
    expect(mock.pictures[4].status).toBe('candidate')
    expect(mock.decisions[5]?.at(-1)?.status).toBe('candidate')
  })

  it('can restore an explicitly chosen archived picture', async () => {
    mock.pictures[0].status = 'superseded'
    const { user } = openApp('/pictures/1')
    await user.click(await screen.findByRole('button', { name: 'Restore this version' }))
    expect(mock.pictures[0].status).toBe('approved')
  })

  it('cancels rejection without changing the candidate or history', async () => {
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.type(screen.getByLabelText(/Reason for rejection/), 'Do not reject yet')
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByLabelText(/Reason for rejection/)).not.toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('candidate')
    expect(mock.decisions[5] ?? []).toHaveLength(0)
  })

  it('keeps a rejected picture when reopening fails', async () => {
    mock.pictures[4].status = 'rejected'
    server.use(unapproveFails)
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reopen for review' }))
    expect(await screen.findByText('The server could not answer (503). The picture was not reopened.')).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('rejected')
  })

  it('labels a polygon whose points are not supplied instead of inventing geometry', async () => {
    mock.regions[5] = [
      {
        id: 'outline',
        label: 'Outline',
        shape: 'polygon',
        points: null,
        x0: null,
        y0: null,
        x1: null,
        y1: null,
        x: null,
        y: null,
        r: null,
      },
    ]
    openApp('/pictures/5')
    expect(await screen.findByText('Outline: polygon (points not supplied)')).toBeInTheDocument()
  })

  it('shows saved decision evidence and a separate history error', async () => {
    mock.decisions[1] = [
      { picture_id: 1, status: 'approved', note: 'Checked the original drawing', actor: 'reviewer', created: '2026-12-20T12:00:00Z' },
    ]
    openApp('/pictures/1')
    expect(await screen.findByText('Checked the original drawing')).toBeInTheDocument()
    expect(screen.getByText('reviewer')).toBeInTheDocument()
    server.use(decisionsError)
    openApp('/pictures/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
