// The app's route tree, in its own module so the app (main.tsx), the jsdom tests (renderRoutes from
// strata-react/testing) and the stories build their routers from the same objects: a test that
// hand-copied the tree would keep passing after the app's routes changed.
//
// Routes are real paths (/requests, /settings?tab=appearance), not #hashes: the server answers every
// page path with the app (src/etch/server/app.py), so a reload or a shared link opens that screen,
// and anything a person would link to (sort, tab, page) lives in the URL's search.
import type { RouteObject } from 'react-router'
import { RouteError } from 'strata-react'
import { BrowseScreen } from './screens/BrowseScreen'
import { CompareScreen } from './screens/CompareScreen'
import { ContestedScreen } from './screens/ContestedScreen'
import { ModelScreen } from './screens/ModelScreen'
import { ModelsScreen } from './screens/ModelsScreen'
import { ConceptScreen } from './screens/ConceptScreen'
import { ConceptsScreen } from './screens/ConceptsScreen'
import { Layout } from './screens/Layout'
import { LibraryScreen } from './screens/LibraryScreen'
import { LooksScreen } from './screens/LooksScreen'
import { MaterialScreen } from './screens/MaterialScreen'
import { MaterialsScreen } from './screens/MaterialsScreen'
import { NotFoundScreen } from './screens/NotFoundScreen'
import { PartsScreen } from './screens/PartsScreen'
import { PictureScreen } from './screens/PictureScreen'
import { RequestsScreen } from './screens/RequestsScreen'
import { ReviewScreen } from './screens/ReviewScreen'
import { SettingsScreen } from './screens/SettingsScreen'
import { SoundRequestsScreen } from './screens/SoundRequestsScreen'
import { SoundReviewScreen } from './screens/SoundReviewScreen'
import { SoundScreen } from './screens/SoundScreen'
import { SoundsScreen } from './screens/SoundsScreen'
import { SystemScreen } from './screens/SystemScreen'

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    // a throw outside the shell's own boundaries shows Strata's page, not the router's
    errorElement: <RouteError />,
    children: [
      { index: true, element: <LibraryScreen /> },
      { path: 'browse', element: <BrowseScreen /> },
      { path: 'pictures/:id', element: <PictureScreen /> },
      { path: 'pictures/:id/parts', element: <PartsScreen /> },
      { path: 'review', element: <ReviewScreen /> },
      { path: 'concepts', element: <ConceptsScreen /> },
      { path: 'concepts/:id', element: <ConceptScreen /> },
      { path: 'requests', element: <RequestsScreen /> },
      { path: 'system', element: <SystemScreen /> },
      { path: 'settings', element: <SettingsScreen /> },
      { path: 'models', element: <ModelsScreen /> },
      { path: 'models/compare', element: <ContestedScreen /> },
      { path: 'models/compare/:id', element: <CompareScreen /> },
      { path: 'models/:id', element: <ModelScreen /> },
      { path: 'looks', element: <LooksScreen /> },
      { path: 'materials', element: <MaterialsScreen /> },
      { path: 'materials/:id', element: <MaterialScreen /> },
      { path: 'sounds', element: <SoundsScreen /> },
      { path: 'sounds/review', element: <SoundReviewScreen /> },
      { path: 'sounds/requests', element: <SoundRequestsScreen /> },
      { path: 'sounds/:id', element: <SoundScreen /> },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
]
