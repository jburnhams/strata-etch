import type { Meta, StoryObj } from '@storybook/react-vite'
import { soundsEmpty, soundsError, soundsLoading, soundsLong } from '../src/mocks/sounds/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Sounds',
  render: () => <AppAt route="/sounds" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const AllStatuses: Story = { render: () => <AppAt route="/sounds?status=all" /> }
export const NothingFits: Story = { render: () => <AppAt route="/sounds?q=trumpet" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(soundsLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(...soundsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(soundsError) }
export const Long: Story = { beforeEach: ({ msw }) => msw.use(...soundsLong), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
