import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { fireEvent, waitFor } from '@testing-library/react'
import { approveFails, decisionsError, pictureError, rejectFails, unapproveFails } from '../../src/mocks/handlers'
import { detailOf } from '../../src/mocks/fixtures'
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
      elements: [{ shape: 'outline' }, { shape: 'label' }],
      relations: ['Wales borders England'],
      labels: ['Wales'],
      forbidden: [],
      first_scene: '',
      canvas: { width: 640, height: 480 },
    }
    mock.regions[5] = [
      {
        id: 'wales',
        label: 'Wales',
        shape: 'polygon',
        more: null,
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
      {
        id: 'border',
        label: 'Border',
        shape: 'rect',
        more: null,
        points: null,
        x0: 0.1,
        y0: 0.2,
        x1: 0.4,
        y1: 0.7,
        x: null,
        y: null,
        r: null,
      },
      {
        id: 'hub',
        label: 'Hub',
        shape: 'circle',
        more: null,
        points: null,
        x0: null,
        y0: null,
        x1: null,
        y1: null,
        x: 0.4,
        y: 0.3,
        r: 0.05,
      },
    ]
    openApp('/pictures/5')
    expect(await screen.findByText('UK country map')).toBeInTheDocument()
    expect(screen.getByText(/Wales: 3 polygon points/)).toBeInTheDocument()
    expect(screen.getByText('Border: rect 0.1,0.2 to 0.4,0.7')).toBeInTheDocument()
    expect(screen.getByText('Hub: circle at 0.4,0.3, radius 0.05')).toBeInTheDocument()
    expect(screen.getByText('Wales borders England')).toBeInTheDocument()
    expect(screen.getByText(/outline[\s\S]*label/)).toHaveTextContent('{"shape":"outline"} {"shape":"label"}')
    expect(await screen.findByText('No recorded decisions')).toBeInTheDocument()
  })

  it('shows how a drawn candidate was made, its library check and the pictures it sits beside', async () => {
    mock.drawings[5] = {
      job_id: 9,
      author_model: 'free',
      judge_model: 'free',
      cost_usd: 0,
      agent_run_id: 11939,
      agent_run_url: 'https://example.test/runs/11939',
    }
    mock.others[5] = [{ id: 1, look: 'noto' }]
    openApp('/pictures/5')
    const link = await screen.findByRole('link', { name: 'Run 11939 in strata-agent' })
    expect(link).toHaveAttribute('href', 'https://example.test/runs/11939')
    expect(await screen.findByText('Unclear')).toBeInTheDocument()
    expect(screen.getByText('cat, score 0.6')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /in noto/ })).toBeInTheDocument()
    expect(screen.getByText('Drawing job')).toBeInTheDocument()
  })

  it('says so when a candidate has no check yet, and shows a drawing without a run link', async () => {
    mock.checks[5] = null
    mock.drawings[5] = {
      job_id: 9,
      author_model: 'free',
      judge_model: 'free',
      cost_usd: 0,
      agent_run_id: 12,
      agent_run_url: '',
    }
    openApp('/pictures/5')
    expect(await screen.findByText('No check')).toBeInTheDocument()
    expect(screen.getByText('Run 12')).toBeInTheDocument()
  })

  it('shows a matching check, and an older drawing that has no agent run', async () => {
    mock.checks[5] = {
      picture_id: 5,
      model: 'clip-vit-bigg',
      verdict: 'something-new',
      best_concept: null,
      best_score: null,
      own_score: 0.83,
      own_rank: 1,
      nearest_picture_id: 1,
      nearest_similarity: 0.77,
    }
    mock.drawings[5] = {
      job_id: 3,
      author_model: 'free',
      judge_model: 'free',
      cost_usd: 0,
      agent_run_id: null,
      agent_run_url: '',
    }
    openApp('/pictures/5')
    expect(await screen.findByText('something-new')).toBeInTheDocument()
    expect(screen.getByText('score 0.83, rank 1')).toBeInTheDocument()
    expect(screen.getByText('none, score none')).toBeInTheDocument()
  })

  it('rejects a pending candidate with a bounded note', async () => {
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.selectOptions(screen.getByLabelText('Reason'), 'Unclear or confusing')
    await user.type(screen.getByLabelText(/In your own words/), 'Label overlap')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText('Label overlap')).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('rejected')
    expect(mock.decisions[5]?.at(-1)).toMatchObject({ actor: 'operator', note: 'Label overlap', reason: 'unclear' })
    expect(screen.getByText('Unclear or confusing')).toBeInTheDocument()
  })

  it('says of each decision on a drawing whether strata-agent knows of it', async () => {
    const event = { picture_id: 5, status: 'rejected', note: '', actor: 'operator', created: '2026-12-21T12:00:00Z', reason: '' as const }
    mock.decisions[5] = [
      { ...event, told: 'sent', answer: '' },
      { ...event, told: 'replaced', answer: '' },
      { ...event, told: 'refused', answer: 'Unknown drawing.' },
      { ...event, told: 'waiting', answer: '' },
      { ...event, told: 'waiting', answer: 'Cannot reach strata-agent.' },
    ]
    openApp('/pictures/5')
    expect(await screen.findByText('Told')).toBeInTheDocument()
    expect(screen.getByText('Not told: replaced by a later decision')).toBeInTheDocument()
    expect(screen.getByText('Refused it. Unknown drawing.')).toBeInTheDocument()
    expect(screen.getByText('Not told yet')).toBeInTheDocument()
    expect(screen.getByText('Not told yet, trying again. Cannot reach strata-agent.')).toBeInTheDocument()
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
    await user.type(screen.getByLabelText(/In your own words/), 'Do not reject yet')
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByLabelText(/In your own words/)).not.toBeInTheDocument()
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
        more: null,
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

  it('keeps all rejection controls disabled until the write is accepted', async () => {
    let release!: () => void
    const answer = new Promise<void>(resolve => {
      release = resolve
    })
    let writes = 0
    server.use(
      http.post('/api/pictures/:picture_id/reject', async () => {
        writes += 1
        await answer
        const picture = { ...mock.pictures[4], status: 'rejected' as const, decided: '2026-12-21T12:00:00Z' }
        mock.pictures[4] = picture
        mock.decisions[5] = [
          {
            picture_id: 5,
            status: 'rejected',
            note: 'Needs adjustment',
            actor: 'operator',
            created: picture.decided,
            reason: '',
            told: null,
            answer: '',
          },
        ]
        return HttpResponse.json({ ...detailOf(picture), decided: picture.decided })
      }),
    )
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const note = screen.getByRole<HTMLInputElement>('textbox', { name: /In your own words/ })
    await user.type(note, 'Needs adjustment')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByRole('textbox', { name: /In your own words/ })).toBeDisabled()
    expect(note).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Rejecting…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled()
    // A programmatic submit cannot turn a pending review into a second HTTP write, even though native disabled controls
    // already block clicks and Enter.
    fireEvent.submit(note.form as HTMLFormElement)
    await user.keyboard('{Enter}')
    release()
    expect(await screen.findByRole('button', { name: 'Reopen for review' })).toBeInTheDocument()

    expect(writes).toBe(1)
  })

  it('cancelling before submit does not write or refetch the review', async () => {
    let requests = 0
    const countRequest = () => {
      requests += 1
    }
    server.events.on('request:start', countRequest)
    const { user } = openApp('/pictures/5')
    try {
      await screen.findByText(/^Not approved: imported/)
      await screen.findByText('No recorded decisions')
      const beforeCancel = requests
      await user.click(screen.getByRole('button', { name: 'Reject' }))
      await user.type(screen.getByRole('textbox', { name: /In your own words/ }), 'Changed my mind')
      await user.click(screen.getByRole('button', { name: 'Cancel' }))
      expect(screen.queryByRole('textbox', { name: /In your own words/ })).not.toBeInTheDocument()
      expect(requests).toBe(beforeCancel)
      expect(mock.pictures[4].status).toBe('candidate')
    } finally {
      server.events.removeListener('request:start', countRequest)
    }
  })

  it('keeps an accepted rejection when reads fail, then retries reads without another write', async () => {
    let stale = false
    let writes = 0
    server.use(
      http.get('/api/pictures/:picture_id', ({ params }) =>
        stale && params.picture_id === '5'
          ? HttpResponse.json({ detail: 'detail read failed' }, { status: 503 })
          : HttpResponse.json(detailOf(mock.pictures[Number(params.picture_id) - 1])),
      ),
      http.get('/api/pictures/:picture_id/decisions', ({ params }) =>
        stale && params.picture_id === '5'
          ? HttpResponse.json({ detail: 'history read failed' }, { status: 503 })
          : HttpResponse.json(mock.decisions[Number(params.picture_id)] ?? []),
      ),
      http.post('/api/pictures/:picture_id/reject', async ({ request }) => {
        writes += 1
        const note = ((await request.json()) as { note: string }).note
        mock.pictures[4].status = 'rejected'
        mock.decisions[5] = [
          {
            picture_id: 5,
            status: 'rejected',
            note,
            actor: 'operator',
            created: '2026-12-21T12:00:00Z',
            reason: '',
            told: null,
            answer: '',
          },
        ]
        stale = true
        return HttpResponse.json({ ...detailOf(mock.pictures[4]), decided: '2026-12-21T12:00:00Z' })
      }),
    )
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    const staleRead = () =>
      expect(screen.getAllByRole('status').filter(node => node.textContent?.includes('Showing data from'))).toHaveLength(2)
    await waitFor(staleRead)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Reopen for review' })).toBeInTheDocument())

    expect(screen.getByRole('img', { name: 'banana' })).toBeInTheDocument()
    expect(screen.getByText(/Rejected · Noto colour emoji/)).toBeInTheDocument()
    expect(screen.getAllByText('The server could not answer (503). Nothing was changed.', { exact: false })).toHaveLength(2)
    expect(screen.queryByText('The picture was not rejected.', { exact: false })).not.toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getAllByRole('button', { name: 'Try again' })).toHaveLength(2)
      for (const retry of screen.getAllByRole('button', { name: 'Try again' })) expect(retry).toBeEnabled()
    })
    stale = false
    for (const retry of screen.getAllByRole('button', { name: 'Try again' })) await user.click(retry)
    expect(await screen.findByRole('heading', { name: /^Rejected on / })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'banana' })).toBeInTheDocument()
    expect(screen.getByText(/Rejected · Noto colour emoji/)).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText(/Showing data from/)).not.toBeInTheDocument())
    expect(writes).toBe(1)
  })

  it('keeps a pending approval disabled and preserves its original completion label', async () => {
    let release!: () => void
    let writes = 0
    const answer = new Promise<void>(resolve => {
      release = resolve
    })
    server.use(
      http.post('/api/pictures/:picture_id/approve', async () => {
        writes += 1
        await answer
        mock.pictures[4].status = 'approved'
        return HttpResponse.json(detailOf(mock.pictures[4]))
      }),
      http.post('/api/pictures/:picture_id/reject', () => {
        throw new Error('a second review must not be sent')
      }),
    )
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const note = screen.getByRole('textbox', { name: /In your own words/ })
    await user.type(note, 'Not submitted')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    const pendingApprove = await screen.findByRole('button', { name: 'Approving…' })
    expect(pendingApprove).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeDisabled()
    expect(screen.getByRole('textbox', { name: /In your own words/ })).toBeDisabled()
    expect(note).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
    await user.keyboard('{Enter}')
    release()
    expect(await screen.findByText('Approved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(writes).toBe(1)
  })

  it('recovers an approval when refetch fails, without writing twice', async () => {
    let stale = false
    let writes = 0
    const reads: string[] = []
    server.use(
      http.get('/api/pictures/5', () => {
        reads.push('detail')
        return stale ? HttpResponse.json({ detail: 'Detail read failed' }, { status: 503 }) : HttpResponse.json(detailOf(mock.pictures[4]))
      }),
      http.get('/api/pictures/5/decisions', () => {
        reads.push('history')
        return stale ? HttpResponse.json({ detail: 'History read failed' }, { status: 503 }) : HttpResponse.json(mock.decisions[5] ?? [])
      }),
      http.post('/api/pictures/5/approve', () => {
        writes += 1
        mock.pictures[4].status = 'approved'
        stale = true
        return HttpResponse.json({ ...detailOf(mock.pictures[4]), decided: '2026-12-21T12:00:00Z' })
      }),
    )
    const { user } = openApp('/pictures/5')
    await screen.findByRole('button', { name: 'Approve' })
    await screen.findByText('No recorded decisions')
    const initialDetailReads = reads.filter(read => read === 'detail').length
    const initialHistoryReads = reads.filter(read => read === 'history').length
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    const staleRead = () =>
      expect(screen.getAllByRole('status').filter(node => node.textContent?.includes('Showing data from'))).toHaveLength(2)
    await waitFor(staleRead)
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Try again' })).toHaveLength(2))
    expect(await screen.findByText('Approved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(screen.queryByText('The decision was not saved.', { exact: false })).toBeNull()
    await waitFor(() => {
      // Both failed reads must settle before recovery, so this test does not change the response mid-fetch.
      expect(screen.getAllByRole('button', { name: 'Try again' })).toHaveLength(2)
      for (const retry of screen.getAllByRole('button', { name: 'Try again' })) expect(retry).toBeEnabled()
      expect(reads.filter(read => read === 'detail')).toHaveLength(initialDetailReads + 1)
      expect(reads.filter(read => read === 'history')).toHaveLength(initialHistoryReads + 1)
    })
    stale = false
    for (const retry of screen.getAllByRole('button', { name: 'Try again' })) await user.click(retry)
    await waitFor(() => expect(screen.queryByText(/Showing data from/)).not.toBeInTheDocument())
    expect(writes).toBe(1)
    expect(reads.filter(read => read === 'detail')).toHaveLength(initialDetailReads + 2)
    expect(reads.filter(read => read === 'history')).toHaveLength(initialHistoryReads + 2)
  })

  it('shows saved decision evidence and a separate history error', async () => {
    mock.decisions[1] = [
      {
        picture_id: 1,
        status: 'approved',
        note: 'Checked the original drawing',
        actor: 'reviewer',
        created: '2026-12-20T12:00:00Z',
        reason: '',
        told: null,
        answer: '',
      },
    ]
    openApp('/pictures/1')
    expect(await screen.findByText('Checked the original drawing')).toBeInTheDocument()
    expect(screen.getByText('reviewer')).toBeInTheDocument()
    server.use(decisionsError)
    openApp('/pictures/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
