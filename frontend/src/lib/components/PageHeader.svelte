<script lang="ts">
	import { providePageTitle } from '#lib/title.svelte.ts';
	import type { Snippet } from 'svelte';

	/**
	 * The head of a page: its title, set like a book (Newsreader, `title-admin`), and what
	 * belongs next to it. The title is also the one of the browser's tab.
	 */
	let {
		title,
		note,
		badge,
		actions
	}: {
		title: string;
		/** One quiet line under the title: what the page holds right now. */
		note?: string;
		/** Shown right after the title, e.g. a count or a state. */
		badge?: Snippet;
		/** Buttons at the right edge; below the title on narrow screens. */
		actions?: Snippet;
	} = $props();

	providePageTitle(() => title);
</script>

<header class="mb-6 flex flex-wrap items-end justify-between gap-x-3 gap-y-4">
	<div class="min-w-0">
		<h1 class="flex flex-wrap items-center gap-x-3 gap-y-1 title-admin">
			{title}
			{#if badge}
				<!-- Badges are not titles: they keep the face of the text, not Newsreader. -->
				<span class="inline-flex items-center font-sans tracking-normal">{@render badge()}</span>
			{/if}
		</h1>
		{#if note}<p class="mt-1 text-fg-muted">{note}</p>{/if}
	</div>
	{#if actions}
		<div class="flex flex-wrap items-center gap-2">{@render actions()}</div>
	{/if}
</header>
