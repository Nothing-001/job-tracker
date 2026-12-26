import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './auth'
import { FeedbackProvider } from './components/Feedback'
import { initPwa } from './pwa'
import { applyTheme } from './theme'
import './index.css'

applyTheme()
initPwa()
document.addEventListener('touchstart', () => {}, { passive: true }) // an iPhone shows what's pressed (:active) only on a page that listens for touches

const app = (
  <FeedbackProvider>
    <AuthProvider>
      <App />
    </AuthProvider>
  </FeedbackProvider>
)
const router = createBrowserRouter([{ path: '*', element: app }]) // the kind that can ask before you leave a page (useSaved)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
