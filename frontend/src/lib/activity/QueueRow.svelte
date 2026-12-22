<script lang="ts">
	import type { QueueEntry } from '#lib/api/activity.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import QueueItem from '#lib/titles/QueueItem.svelte';
	import { kindLabel } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';

	/** A download in the shared queue: the title it is for, then the download itself. */
	let { item }: { item: QueueEntry } = $props();

	const title = $derived(item.title);
	const meta = $derived(
		title ? [title.year, t(kindLabel[title.kind])].filter(Boolean).join(' · ') : ''
	);
</script>

<li class="flex min-w-0 items-start gap-3 px-3 py-3">
	{#if title}
		{@const href = resolve('/titles/[id]', { id: String(title.id) })}
		<a {href} class="w-12 shrink-0" tabindex="-1" aria-hidden="true">
			<Poster src={posterUrl(title, 'small')} title={title.name} kind={title.kind} />
		</a>
		<div class="grid min-w-0 flex-1 gap-2">
			<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				<a {href} class="font-semibold [overflow-wrap:anywhere] hover:underline">{title.name}</a>
				<span class="text-xs text-fg-muted">{meta}</span>
			</span>
			<QueueItem {item} />
		</div>
	{:else}
		<span class="w-12 shrink-0" aria-hidden="true"><Poster title="" /></span>
		<div class="grid min-w-0 flex-1 gap-2">
			<span class="text-sm font-semibold text-fg-muted">{t('activity.queue.noTitle')}</span>
			<QueueItem {item} />
		</div>
	{/if}
</li>
