import { createRoot } from 'react-dom/client'
import { App } from './App'
import { Gate } from './management'
import './styles.css'
import './dashboard.css'

createRoot(document.getElementById('root')!).render(<Gate>{onLocked => <App onLocked={onLocked} />}</Gate>)
