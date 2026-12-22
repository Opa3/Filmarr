<script lang="ts">
	import { Clapperboard, Tv } from '@lucide/svelte';

	/**
	 * The poster of a film or a series, always 2:3. Without a picture, or if it does not load,
	 * a quiet placeholder with the title stands in. The width comes from where it is put.
	 */
	let {
		src = null,
		title,
		kind = 'movie'
	}: {
		/** Address of the picture, `null`: there is none. */
		src?: string | null;
		/** Title of the film or series: the text of the picture and of the placeholder. */
		title: string;
		kind?: 'movie' | 'series';
	} = $props();

	/** The address that failed to load, so a new address gets its own try. */
	let failed = $state<string | null>(null);
	const Icon = $derived(kind === 'series' ? Tv : Clapperboard);
</script>

<div class="relative aspect-[2/3] overflow-hidden rounded-poster bg-surface-sunken">
	{#if src && failed !== src}
		<img
			{src}
			alt={title}
			loading="lazy"
			decoding="async"
			onerror={() => (failed = src)}
			class="size-full object-cover"
		/>
	{:else}
		<div
			class="grid size-full content-center justify-items-center gap-2 border border-border p-3 text-center text-fg-faint"
			style:border-radius="inherit"
		>
			<Icon class="size-7" aria-hidden="true" />
			<span class="line-clamp-3 font-title text-[0.9375rem] leading-tight text-fg-muted"
				>{title}</span
			>
		</div>
	{/if}
</div>
