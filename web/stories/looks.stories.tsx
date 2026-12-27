import type { Meta, StoryObj } from '@storybook/react-vite'
import { renderTooBig } from '../src/mocks/looks'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Looks',
  render: () => <AppAt route="/looks" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Gallery: Story = {}
export const Phone: Story = { tags: ['visual-phone'] }
export const ModelInALook: Story = { render: () => <AppAt route="/models/3?look=pencil" /> }
export const RenderTooBig: Story = {
  render: () => <AppAt route="/models/3?look=lamplit" />,
  beforeEach: ({ msw }) => msw.use(renderTooBig),
}
