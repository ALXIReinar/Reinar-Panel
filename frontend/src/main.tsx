import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import '@fontsource/ibm-plex-mono/600.css';
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@/i18n';
import '@/styles/globals.css';

import { App } from '@/App';
import { tryReloadForChunkError } from '@/utils/chunkRecovery';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

// При выкладке нового SPA-бандла перехватываем устаревший чанк Vite и один раз перезагружаем вкладку
window.addEventListener('vite:preloadError', (event) => {
  if (tryReloadForChunkError()) {
    event.preventDefault();
  }
});

const rootEl = document.getElementById('root');
if (!rootEl) {
  throw new Error('Root element #root not found');
}

createRoot(rootEl).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
