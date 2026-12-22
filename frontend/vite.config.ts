import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vitest/config';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';

// Where the backend runs during development (`uv run filmarr` in ../backend).
const backend = process.env.FILMARR_BACKEND_URL ?? 'http://localhost:8586';

export default defineConfig({
	plugins: [
		tailwindcss(),
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},

			// The UI is a single-page app. The backend serves the build output and answers every
			// unknown path with index.html (see backend/src/filmarr/api/spa.py).
			adapter: adapter({ fallback: 'index.html' })
		})
	],
	server: {
		// The setup assistant builds in the skill for Hermes from the docs (src/lib/setup/skill.ts).
		fs: { allow: ['../docs/hermes'] },
		proxy: {
			'/api': backend,
			'/healthz': backend
		}
	},
	test: {
		expect: { requireAssertions: true },
		projects: [
			{
				extends: './vite.config.ts',
				test: {
					name: 'unit',
					environment: 'node',
					include: ['src/**/*.{test,spec}.{js,ts}'],
					exclude: ['src/**/*.svelte.{test,spec}.{js,ts}']
				}
			}
		]
	}
});
