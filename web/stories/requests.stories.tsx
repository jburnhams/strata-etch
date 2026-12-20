import type { Meta, StoryObj } from '@storybook/react-vite'
import { askFails, removeFails, requestsEmpty, requestsError, requestsLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Requests',
  render: () => <AppAt route="/requests" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(requestsLoading) }
export const Nothing: Story = { beforeEach: ({ msw }) => msw.use(requestsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(requestsError) }
/** Asking fails; fill in the form and press Ask for picture to see it. */
export const AskingFails: Story = { beforeEach: ({ msw }) => msw.use(askFails), tags: ['no-visual'] }
/** Removing fails; press Remove and wait out the Undo window to see the request come back. */
export const RemovingFails: Story = { beforeEach: ({ msw }) => msw.use(removeFails), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
