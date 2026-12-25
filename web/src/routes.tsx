// The app's route tree, in its own module so the app (main.tsx), the jsdom tests (renderRoutes from
// strata-react/testing) and the stories build their routers from the same objects: a test that
// hand-copied the tree would keep passing after the app's routes changed.
//
// Routes are real paths (/requests, /settings?tab=appearance), not #hashes: the server answers every
// page path with the app (src/etch/server/app.py), so a reload or a shared link opens that screen,
// and anything a person would link to (sort, tab, page) lives in the URL's search.
import type { RouteObject } from 'react-router'
import { ConceptScreen } from './screens/ConceptScreen'
import { ConceptsScreen } from './screens/ConceptsScreen'
import { Layout } from './screens/Layout'
import { LibraryScreen } from './screens/LibraryScreen'
import { NotFoundScreen } from './screens/NotFoundScreen'
import { PictureScreen } from './screens/PictureScreen'
import { RequestsScreen } from './screens/RequestsScreen'
import { ReviewScreen } from './screens/ReviewScreen'
import { SettingsScreen } from './screens/SettingsScreen'
import { SystemScreen } from './screens/SystemScreen'

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <LibraryScreen /> },
      { path: 'pictures/:id', element: <PictureScreen /> },
      { path: 'review', element: <ReviewScreen /> },
      { path: 'concepts', element: <ConceptsScreen /> },
      { path: 'concepts/:id', element: <ConceptScreen /> },
      { path: 'requests', element: <RequestsScreen /> },
      { path: 'system', element: <SystemScreen /> },
      { path: 'settings', element: <SettingsScreen /> },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
]
