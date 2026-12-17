import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

// После деплоя у открытого клиента могут остаться старые хеши чанков.
// При ошибке догрузки чанка один раз перезагружаем страницу.
window.addEventListener('vite:preloadError', () => {
  const key = 'pricemaster:chunk-reload'
  if (sessionStorage.getItem(key) === '1') return
  sessionStorage.setItem(key, '1')
  window.location.reload()
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
