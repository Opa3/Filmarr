<script lang="ts">
	import type { QueueEntry } from '#lib/api/activity.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { downloadWord, downloadWords } from '#lib/titles/downloads.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import { episodeRange } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';

	/** A download in short, for the overview: title, state, how far and how fast. */
	let { item }: { item: QueueEntry } = $props();

	const word = $derived(downloadWords[downloadWord(item)]);
	const speed = $derived(
		downloadWord(item) === 'downloading' && item.client?.speed ? item.client.speed : null
	);
	const episodes = $derived(episodeRange(item.episodes));
</script>

<li class="flex min-w-0 items-center gap-3 px-4 py-2.5">
	<span class="w-8 shrink-0">
		<Poster
			src={item.title ? posterUrl(item.title, 'small') : null}
			title={item.title?.name ?? ''}
			kind={item.title?.kind}
		/>
	</span>
	<span class="grid min-w-0 flex-1 gap-1">
		<span class="flex min-w-0 items-baseline gap-2">
			{#if item.title}
				<a
					href={resolve('/titles/[id]', { id: String(item.title.id) })}
					class="truncate font-semibold hover:underline">{item.title.name}</a
				>
			{:else}
				<span class="truncate font-semibold text-fg-muted">{item.release}</span>
			{/if}
			{#if episodes}<span class="text-xs whitespace-nowrap text-fg-muted">{episodes}</span>{/if}
		</span>
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
			<StatusBadge label={t(word.label)} tone={word.tone} />
			{#if speed}
				<span class="text-xs whitespace-nowrap text-fg-muted"
					>{t('titles.download.speed', { speed: formatBytes(speed, i18n.locale) })}</span
				>
			{/if}
		</span>
		<Progress value={item.progress} tone={word.tone} label={item.title?.name ?? item.release} />
	</span>
</li>
