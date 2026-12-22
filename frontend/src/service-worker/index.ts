/**
 * The service worker of the web UI. Today it only shows the Web Push messages of Filmarr
 * (`push.ts`, docs/benachrichtigungen.md); it caches nothing, so every page comes fresh from
 * the server. Another part (an offline shell, say) is a module of its own next to it.
 */
import { self } from '$app/service-worker';
import { installPush } from './push';

installPush(self);

// Take over at once: there is no cache that an older worker would still serve.
self.addEventListener('install', () => void self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
