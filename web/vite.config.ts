import type { IncomingMessage } from 'node:http'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// Пути API из ТЗ монтируются без общего префикса, поэтому
// в dev проксируем каждый префикс на FastAPI — без CORS и без правок
// фронтенд-кода. В проде то же делают nginx (см. web/nginx.conf).
const API_PREFIXES = [
  'auth',
  'health',
  'stores',
  'products',
  'inventory',
  'wms',
  'barcodes',
  'recommendations',
  'analytics',
  'users',
]

export default defineConfig({
  // Относительные пути работают и в nginx SPA, и в Capacitor (локальная stats).
  base: './',
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'pwa-icon.svg', 'pwa-192.png', 'pwa-512.png'],
      manifest: {
        name: 'PriceMaster',
        short_name: 'PriceMaster',
        description: 'Агентное динамическое ценообразование для малого ритейла',
        lang: 'ru',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        theme_color: '#2563eb',
        background_color: '#ffffff',
        icons: [
          {
            src: 'pwa-icon.svg',
            sizes: 'any',
            type: 'image/svg+xml',
            purpose: 'any',
          },
          {
            src: 'pwa-192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: 'pwa-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: 'pwa-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,svg,png,ico,woff2}'],
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [new RegExp(`^/(${API_PREFIXES.join('|')})/`)],
        clientsClaim: true,
        skipWaiting: true,
        cleanupOutdatedCaches: true,
        runtimeCaching: [
          {
            urlPattern: ({ sameOrigin, url }) =>
              sameOrigin && url.pathname.startsWith('/assets/'),
            handler: 'CacheFirst',
            options: {
              cacheName: 'static-assets',
              cacheableResponse: { statuses: [0, 200] },
            },
          },
        ],
      },
    }),
  ],
  build: {
    rolldownOptions: {
      checks: {
        bundlerTimings: false,
      },
    },
  },
  server: {
    port: 5173,
    proxy: Object.fromEntries(
      API_PREFIXES.map((prefix) => [
        `/${prefix}`,
        {
          target: process.env.VITE_API_TARGET ?? 'http://localhost:8000',
          changeOrigin: true,
          bypass(req: IncomingMessage) {
            const accept = req.headers.accept
            return typeof accept === 'string' && accept.includes('text/html') ? false : undefined
          },
        },
      ]),
    ),
  },
})
