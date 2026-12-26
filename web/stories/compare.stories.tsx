import type { Meta, StoryObj } from '@storybook/react-vite'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Compare models',
  render: () => <AppAt route="/models/compare/1" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const SideBySide: Story = {}
export const Things: Story = { render: () => <AppAt route="/models/compare" /> }
export const Phone: Story = { tags: ['visual-phone'] }
