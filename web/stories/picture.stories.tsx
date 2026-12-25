import type { Meta, StoryObj } from '@storybook/react-vite'
import { approveFails, pictureError, pictureLoading } from '../src/mocks/handlers'
import { mock } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Picture',
  render: () => <AppAt route="/pictures/1" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** An approved picture: Unapprove is the outline button. */
export const Approved: Story = {}
/** A picture waiting for a decision: Approve is the filled button. */
export const WaitingForApproval: Story = { render: () => <AppAt route="/pictures/5" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(pictureLoading) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(pictureError) }
export const NoSuchPicture: Story = { render: () => <AppAt route="/pictures/99" /> }
/** Approving fails; press Approve to see it. */
export const ApprovingFails: Story = {
  render: () => <AppAt route="/pictures/5" />,
  beforeEach: ({ msw }) => msw.use(approveFails),
  tags: ['no-visual'],
}
export const Phone: Story = { tags: ['visual-phone'] }

/** A real structured brief for the review panel, not a model-quality result. */
export const StructuredCandidate: Story = {
  ...WaitingForApproval,
  beforeEach: () => {
    mock.specs[5] = {
      kind: 'illustration',
      alt: 'The parts of a banana a learner can recognise',
      elements: [
        { id: 'fruit', shape: 'oval' },
        { id: 'stem', shape: 'line' },
      ],
      relations: ['stem joins the fruit'],
      labels: ['fruit', 'stem'],
      forbidden: [],
      first_scene: '',
      canvas: { width: 256, height: 256 },
    }
    mock.regions[5] = [
      {
        id: 'fruit',
        label: 'Fruit',
        shape: 'rect',
        more: null,
        points: null,
        x0: 0.2,
        y0: 0.3,
        x1: 0.7,
        y1: 0.8,
        x: null,
        y: null,
        r: null,
      },
      {
        id: 'stem',
        label: 'Stem',
        shape: 'circle',
        more: null,
        points: null,
        x0: null,
        y0: null,
        x1: null,
        y1: null,
        x: 0.68,
        y: 0.2,
        r: 0.08,
      },
    ]
  },
}

export const Rejected: Story = {
  render: () => <AppAt route="/pictures/5" />,
  beforeEach: () => {
    mock.pictures[4].status = 'rejected'
    mock.decisions[5] = [
      {
        picture_id: 5,
        status: 'rejected',
        note: 'Labels overlap',
        actor: 'operator',
        created: '2026-12-20T12:00:00Z',
        reason: 'unclear',
        told: 'sent',
        answer: '',
      },
    ]
  },
}

export const Superseded: Story = {
  render: () => <AppAt route="/pictures/1" />,
  beforeEach: () => {
    mock.pictures[0].status = 'superseded'
    mock.decisions[1] = [
      {
        picture_id: 1,
        status: 'superseded',
        note: 'Superseded by a later approved picture.',
        actor: 'operator',
        created: '2026-12-20T12:00:00Z',
        reason: '',
        told: null,
        answer: '',
      },
    ]
  },
}
