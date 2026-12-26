import type { Meta, StoryObj } from '@storybook/react-vite'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Moving parts',
  render: () => <AppAt route="/pictures/1/parts" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** A set waiting for approval, its pivots on the picture. */
export const Waiting: Story = {}
export const NoneYet: Story = { render: () => <AppAt route="/pictures/5/parts" /> }
export const Phone: Story = { tags: ['visual-phone'] }
