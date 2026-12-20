import type { Meta, StoryObj } from '@storybook/react-vite'
import { approveFails, pictureError, pictureLoading } from '../src/mocks/handlers'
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
