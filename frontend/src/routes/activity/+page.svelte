<script lang="ts">
	import {
		historyShowSearch,
		historyShowTypes,
		historyShows,
		readHistoryShow,
		type HistoryShow
	} from '#lib/activity/history.ts';
	import BlockedReleases from '#lib/activity/BlockedReleases.svelte';
	import QueueRow from '#lib/activity/QueueRow.svelte';
	import { totalSpeed } from '#lib/activity/speed.ts';
	import { addressParams } from '#lib/address.ts';
	import { listHistory, listQueue, type QueueEntry } from '#lib/api/activity.ts';
	import { getOverview } from '#lib/api/overview.ts';
	import type { HistoryEntry } from '#lib/api/titles.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import Card from '#lib/components/Card.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { queueSources, reloadOnLive, titleEvents } from '#lib/live/live.ts';
	import Timeline from '#lib/titles/Timeline.svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { untrack } from 'svelte';

	const PAGE_SIZE = 50;

	let queue = $state<QueueEntry[] | null>(null);
	let queueFailed = $state(false);
	/** Downloads in SABnzbd or qBittorrent that belong to no title. */
	let unmatched = $state(0);

	let show = $state<HistoryShow>(readHistoryShow(addressParams()));
	let history = $state<HistoryEntry[] | null>(null);
	let historyFailed = $state(false);
	/** The last page was full: there may be more. */
	let historyMore = $state(false);
	let loadingMore = $state(false);
	let asked = 0;

	async function loadQueue(): Promise<void> {
		try {
			const [found, overview] = await Promise.all([listQueue(), getOverview()]);
			queue = found;
			unmatched = overview.unmatched.downloads ?? 0;
			queueFailed = false;
		} catch {
			queueFailed = true;
		}
	}

	/** The history as far as it was shown, asked again. */
	async function loadHistory(current: HistoryShow, count = PAGE_SIZE): Promise<void> {
		const ticket = ++asked;
		const limit = Math.min(500, Math.max(PAGE_SIZE, count));
		try {
			const found = await listHistory({ types: historyShowTypes(current), limit });
			if (ticket !== asked) return;
			history = found;
			historyMore = found.length === limit;
			historyFailed = false;
		} catch {
			if (ticket !== asked) return;
			historyFailed = true;
		}
	}

	async function more(): Promise<void> {
		if (!history) return;
		loadingMore = true;
		const ticket = asked;
		try {
			const found = await listHistory({
				types: historyShowTypes(show),
				limit: PAGE_SIZE,
				offset: history.length
			});
			if (ticket !== asked) return;
			const known = new Set(history.map((entry) => entry.id));
			history = [...history, ...found.filter((entry) => !known.has(entry.id))];
			historyMore = found.length === PAGE_SIZE;
		} catch {
			historyFailed = true;
		} finally {
			loadingMore = false;
		}
	}

	function changeShow(next: HistoryShow): void {
		show = next;
		history = null;
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/activity')}${historyShowSearch(next)}`, {
			replace: true,
			shallow: true
		});
	}

	$effect(() => {
		void loadQueue();
		// The queues change with every run of the sync (progress), not only with events.
		return reloadOnLive(() => void loadQueue(), {
			events: ['release.', 'download.', 'title.imported'],
			sources: queueSources
		});
	});

	$effect(() => {
		const current = show;
		void loadHistory(current);
		const types = historyShowTypes(current);
		return reloadOnLive(
			() =>
				void loadHistory(
					current,
					untrack(() => history?.length ?? 0)
				),
			{
				events: types.length > 0 ? types : titleEvents
			}
		);
	});

	const speed = $derived(queue ? totalSpeed(queue) : null);
	const showLabels: Record<HistoryShow, string> = $derived({
		all: t('activity.history.all'),
		requests: t('activity.history.requests'),
		downloads: t('activity.history.downloads'),
		arrivals: t('activity.history.arrivals'),
		library: t('activity.history.library')
	});
</script>

<PageHeader title={t('activity.title')} />

<div
	class="grid max-w-5xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none uw:grid-cols-2 uw:items-start"
>
	<Card
		title={t('activity.queue.title')}
		text={queue && queue.length > 0
			? speed !== null
				? t('activity.queue.summarySpeed', {
						count: queue.length,
						speed: formatBytes(speed, i18n.locale)
					})
				: t('activity.queue.summary', { count: queue.length })
			: t('activity.queue.text')}
		flush
	>
		{#if queue === null && queueFailed}
			<div class="flex flex-wrap items-center gap-3 px-4 py-4 text-sm">
				<span class="text-fg-muted">{t('activity.queue.error')}</span>
				<button type="button" class={button.secondary} onclick={loadQueue}
					>{t('common.retry')}</button
				>
			</div>
		{:else if queue === null}
			<p class="px-4 py-4 text-sm text-fg-muted">{t('common.loading')}</p>
		{:else if queue.length === 0}
			<p class="px-4 py-4 text-sm text-fg-muted">{t('activity.queue.empty')}</p>
		{:else}
			<RowList label={t('activity.queue.title')}>
				{#each queue as item (item.key)}
					<QueueRow {item} />
				{/each}
			</RowList>
		{/if}
		{#if unmatched > 0}
			<p class="border-t border-border px-4 py-3 text-xs text-fg-muted">
				{t('activity.queue.unmatched', { count: unmatched })}
			</p>
		{/if}
	</Card>

	{#if !access.readOnly}
		<BlockedReleases />
	{/if}

	<Card title={t('activity.history.title')} text={t('activity.history.text')}>
		<label class="grid w-56 max-w-full gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('activity.history.show')}</span>
			<select
				class={[input, 'h-10']}
				value={show}
				onchange={(event) => changeShow(event.currentTarget.value as HistoryShow)}
			>
				{#each historyShows as value (value)}
					<option {value}>{showLabels[value]}</option>
				{/each}
			</select>
		</label>
		{#if history === null && historyFailed}
			<div class="flex flex-wrap items-center gap-3 text-sm">
				<span class="text-fg-muted">{t('activity.history.error')}</span>
				<button type="button" class={button.secondary} onclick={() => loadHistory(show)}
					>{t('common.retry')}</button
				>
			</div>
		{:else if history === null}
			<p class="text-sm text-fg-muted">{t('common.loading')}</p>
		{:else if history.length === 0}
			<p class="text-sm text-fg-muted">{t('activity.history.empty')}</p>
		{:else}
			<Timeline entries={history} withTitle />
			{#if historyMore}
				<div class="flex justify-center">
					<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
						{loadingMore ? t('common.loading') : t('activity.history.more')}
					</button>
				</div>
			{/if}
		{/if}
	</Card>
</div>
