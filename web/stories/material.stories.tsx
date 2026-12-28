import type { Meta, StoryObj } from '@storybook/react-vite'
import { materialError, materialLoading } from '../src/mocks/materials/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Material',
  render: () => <AppAt route="/materials/1" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Approved: Story = {}
export const Waiting: Story = { render: () => <AppAt route="/materials/3" /> }
export const PlainRejected: Story = { render: () => <AppAt route="/materials/4" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(materialLoading) }
export const NoSuchMaterial: Story = { render: () => <AppAt route="/materials/999" /> }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(materialError) }
export const Phone: Story = { tags: ['visual-phone'] }
