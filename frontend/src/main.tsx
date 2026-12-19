import { createRoot } from 'react-dom/client'
import { App } from './App'
import { ErrorBoundary } from './ErrorBoundary'
import { Gate } from './management'
import './styles.css'
import './dashboard.css'

createRoot(document.getElementById('root')!).render(
  <ErrorBoundary scope="app">
    <Gate>{onLocked => <App onLocked={onLocked} />}</Gate>
  </ErrorBoundary>,
)
