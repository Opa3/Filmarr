<script lang="ts">
	import type { QueueDownload } from '#lib/api/titles.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { durationParts, formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { downloadWord, downloadWords } from './downloads.ts';
	import Progress from './Progress.svelte';
	import { episodeRange } from './status.ts';

	/**
	 * One download: its state, how far it is, how fast and how long still, the release and
	 * where it comes from, and what Radarr or Sonarr say about it (why an import waits).
	 */
	let { item }: { item: QueueDownload } = $props();

	const word = $derived(downloadWords[downloadWord(item)]);
	const client = $derived(item.client);
	const size = $derived(client?.size_bytes ?? item.size_bytes);
	const left = $derived(client?.remaining_bytes ?? item.size_left_bytes);
	const loading = $derived(
		downloadWord(item) === 'downloading' || downloadWord(item) === 'stalled'
	);
	const eta = $derived(
		client?.eta_seconds ??
			(item.estimated_completion
				? Math.max(0, (new Date(item.estimated_completion).getTime() - Date.now()) / 1000)
				: null)
	);
	const episodes = $derived(episodeRange(item.episodes));
	/** What Radarr or Sonarr and the client say, each sentence once. */
	const messages = $derived([
		...new Set(
			[...item.messages, item.error, client?.error].filter((text): text is string => !!text)
		)
	]);
</script>

<div class="grid min-w-0 gap-2">
	<div class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
		<StatusBadge label={t(word.label)} tone={word.tone} />
		{#if episodes}<span class="text-sm font-medium">{episodes}</span>{/if}
		{#if client?.stage}<span class="text-xs text-fg-muted">{client.stage}</span>{/if}
	</div>
	<Progress value={item.progress} tone={word.tone} label={item.release} />
	<p class="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-fg-muted">
		{#if size}
			<span
				>{t('titles.download.size', {
					done: formatBytes(Math.max(0, size - (left ?? 0)), i18n.locale),
					size: formatBytes(size, i18n.locale)
				})}</span
			>
		{/if}
		{#if loading && client?.speed}
			<span>{t('titles.download.speed', { speed: formatBytes(client.speed, i18n.locale) })}</span>
		{/if}
		{#if loading && eta !== null && eta > 0}
			<span
				>{t('titles.download.eta', {
					time: durationParts(eta)
						.map((part) => t(part.key, { count: part.count }))
						.join(' ')
				})}</span
			>
		{/if}
		{#if item.download_client}<span>{item.download_client}</span>{/if}
		{#if item.indexer}<span>{item.indexer}</span>{/if}
		{#if item.quality}<span>{item.quality}</span>{/if}
	</p>
	<p class="font-mono text-xs [overflow-wrap:anywhere] text-fg-muted">{item.release}</p>
	{#if messages.length}
		<ul class="grid gap-0.5 text-xs [overflow-wrap:anywhere] text-warn">
			{#each messages as message (message)}
				<li>{message}</li>
			{/each}
		</ul>
	{/if}
</div>
