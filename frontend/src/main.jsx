import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { initialTheme } from './theme'

// Apply the theme before the first render so there's no flash of the wrong one.
document.documentElement.dataset.theme = initialTheme()

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
