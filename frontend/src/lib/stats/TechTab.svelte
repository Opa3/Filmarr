<script lang="ts">
	import {
		getIndexerStats,
		getStorageStats,
		getTrafficStats,
		type IndexerStats,
		type NamedAmount,
		type StatsPeriod,
		type StorageStats,
		type TrafficStats
	} from '#lib/api/stats.ts';
	import DataTable from '#lib/components/DataTable.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import { button } from '#lib/components/classes.ts';
	import { durationParts, formatBytes, formatDate, formatShare } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import ChartColumn from '@lucide/svelte/icons/chart-column';
	import StackedColumns from './StackedColumns.svelte';
	import StatTile from './StatTile.svelte';
	import { bucketLong, bucketShort, byteTop, formatCount, type Column } from './figures.ts';
	import { ratio } from './people.ts';

	// What the download clients loaded and uploaded, how well each indexer delivers, and how the
	// disks of films and series fill up.
	let { period, zone }: { period: StatsPeriod; zone: string } = $props();

	const tableTitles: Record<StatsPeriod, MessageKey> = {
		days: 'stats.traffic.table.days',
		weeks: 'stats.traffic.table.weeks',
		months: 'stats.traffic.table.months'
	};

	let traffic = $state<TrafficStats | null>(null);
	let indexers = $state<IndexerStats | null>(null);
	let storage = $state<StorageStats | null>(null);
	let failed = $state(false);
	/** Only the newest answer counts when the period changes quickly. */
	let asked = 0;

	async function load(chosen: StatsPeriod): Promise<void> {
		const ticket = ++asked;
		try {
			const [moved, quality, disks] = await Promise.all([
				getTrafficStats(chosen, zone),
				getIndexerStats(chosen, zone),
				getStorageStats(chosen, zone)
			]);
			if (ticket !== asked) return;
			traffic = moved;
			indexers = quality;
			storage = disks;
			failed = false;
		} catch {
			if (ticket !== asked) return;
			failed = true;
		}
	}

	$effect(() => {
		const chosen = period;
		void load(chosen);
		return reloadOnLive(() => void load(chosen), {
			events: ['release.', 'download.'],
			sources: ['stats.sample']
		});
	});

	const count = (value: number): string => formatCount(value, i18n.locale);
	const size = (value: number): string => formatBytes(value, i18n.locale);
	function ratioText(uploaded: number, downloaded: number): string {
		const value = ratio(uploaded, downloaded);
		return value === null
			? '–'
			: new Intl.NumberFormat(i18n.locale, { maximumFractionDigits: 2 }).format(value);
	}

	function long(start: string, chosen: StatsPeriod): string {
		const date = bucketLong(start, chosen, i18n.locale);
		return chosen === 'weeks' ? t('stats.chart.week', { date }) : date;
	}

	const moved = $derived<Column[]>(
		(traffic?.buckets ?? []).map((bucket) => ({
			key: bucket.start,
			short: bucketShort(bucket.start, traffic!.period, i18n.locale),
			long: long(bucket.start, traffic!.period),
			values: [bucket.downloaded, bucket.uploaded]
		}))
	);
	/** Newest first, without the spans nothing moved in. */
	const movedRows = $derived(
		(traffic?.buckets ?? [])
			.filter((bucket) => bucket.downloaded > 0 || bucket.uploaded > 0)
			.toReversed()
	);
	const filled = $derived<Column[]>(
		(storage?.buckets ?? []).map((bucket) => ({
			key: bucket.start,
			short: bucketShort(bucket.start, storage!.period, i18n.locale),
			long: long(bucket.start, storage!.period),
			values: [bucket.used_bytes ?? 0]
		}))
	);

	const groups = $derived<
		{ key: string; title: MessageKey; unnamed: MessageKey; rows: NamedAmount[] }[]
	>([
		{
			key: 'categories',
			title: 'stats.traffic.byCategory',
			unnamed: 'stats.traffic.noCategory',
			rows: traffic?.categories ?? []
		},
		{
			key: 'indexers',
			title: 'stats.traffic.byIndexer',
			unnamed: 'stats.indexers.unknown',
			rows: traffic?.indexers ?? []
		}
	]);

	const growth = $derived.by(() => {
		const value = storage?.growth_per_week ?? null;
		if (value === null) return '–';
		return `${value < 0 ? '−' : '+'}${size(Math.abs(value))}`;
	});
	const full = $derived.by(() => {
		if (!storage || storage.growth_per_week === null) {
			return { value: '–', hint: t('stats.storage.tooShort') };
		}
		const days = storage.days_to_full;
		if (days === null) return { value: '–', hint: t('stats.storage.notGrowing') };
		const value =
			days > 365 ? t('stats.storage.overYear') : t('stats.storage.days', { count: count(days) });
		return { value, hint: t('stats.storage.basis') };
	});

	function duration(seconds: number | null): string {
		if (seconds === null) return '–';
		return durationParts(seconds)
			.map((part) => t(part.key, { count: part.count }))
			.join(' ');
	}

	const stale = $derived(traffic !== null && traffic.period !== period);
</script>

{#if failed && !traffic}
	<EmptyState icon={ChartColumn} text={t('stats.error')}>
		<button type="button" class={button.secondary} onclick={() => load(period)}
			>{t('common.retry')}</button
		>
	</EmptyState>
{:else if !traffic || !indexers || !storage}
	<p class="text-sm text-fg-muted">{t('common.loading')}</p>
{:else}
	<div class={['grid grid-cols-[minmax(0,1fr)] gap-10 transition-opacity', stale && 'opacity-60']}>
		<section aria-labelledby="stats-traffic" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-traffic" class="font-semibold">{t('stats.traffic.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.traffic.text')}</p>
			</div>
			<div class="grid grid-cols-3 gap-3 lg:max-w-3xl">
				<StatTile label={t('stats.traffic.downloaded')} value={size(traffic.downloaded)} />
				<StatTile label={t('stats.traffic.uploaded')} value={size(traffic.uploaded)} />
				<StatTile
					label={t('stats.traffic.ratio')}
					value={ratioText(traffic.uploaded, traffic.downloaded)}
				/>
			</div>
			<div class="rounded-lg border border-border bg-surface-raised p-4">
				<StackedColumns
					title={t(tableTitles[traffic.period])}
					columns={moved}
					series={[
						{ key: 'downloaded', label: t('stats.traffic.downloaded'), mark: 'bg-chart-1' },
						{ key: 'uploaded', label: t('stats.traffic.uploaded'), mark: 'bg-chart-2' }
					]}
					format={size}
					scale={byteTop}
					side
				/>
			</div>
			{#if movedRows.length > 0}
				<DataTable label={t(tableTitles[traffic.period])}>
					{#snippet head()}
						<th scope="col">{t('stats.chart.when')}</th>
						<th scope="col" class="text-right">{t('stats.traffic.downloaded')}</th>
						<th scope="col" class="text-right">{t('stats.traffic.uploaded')}</th>
						<th scope="col" class="text-right">{t('stats.traffic.ratio')}</th>
					{/snippet}
					{#each movedRows as bucket (bucket.start)}
						<tr>
							<th scope="row">{long(bucket.start, traffic!.period)}</th>
							<td class="text-right whitespace-nowrap tabular-nums">{size(bucket.downloaded)}</td>
							<td class="text-right whitespace-nowrap tabular-nums">{size(bucket.uploaded)}</td>
							<td class="text-right tabular-nums">
								{ratioText(bucket.uploaded, bucket.downloaded)}
							</td>
						</tr>
					{/each}
				</DataTable>
				<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-2">
					{#each groups as group (group.key)}
						<div class="grid grid-cols-[minmax(0,1fr)] gap-2">
							<h3 class="text-sm font-semibold">{t(group.title)}</h3>
							<DataTable label={t(group.title)}>
								{#snippet head()}
									<th scope="col">{t('stats.traffic.name')}</th>
									<th scope="col" class="text-right">{t('stats.traffic.downloaded')}</th>
									<th scope="col" class="text-right">{t('stats.traffic.uploaded')}</th>
								{/snippet}
								{#each group.rows as row (row.name)}
									<tr>
										<th scope="row">{row.name || t(group.unnamed)}</th>
										<td class="text-right whitespace-nowrap tabular-nums">
											{size(row.downloaded)}
										</td>
										<td class="text-right whitespace-nowrap tabular-nums">{size(row.uploaded)}</td>
									</tr>
								{/each}
							</DataTable>
						</div>
					{/each}
				</div>
			{/if}
			<p class="text-xs text-fg-muted">
				{traffic.since
					? t('stats.traffic.since', { date: formatDate(traffic.since, i18n.locale) })
					: t('stats.traffic.notYet')}
			</p>
		</section>

		<section aria-labelledby="stats-indexers" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-indexers" class="font-semibold">{t('stats.indexers.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.indexers.text')}</p>
			</div>
			{#if indexers.indexers.length === 0}
				<p class="text-sm text-fg-muted">{t('stats.indexers.nothing')}</p>
			{:else}
				<DataTable label={t('stats.indexers.title')}>
					{#snippet head()}
						<th scope="col">{t('stats.indexers.indexer')}</th>
						<th scope="col" class="text-right">{t('stats.indexers.downloads')}</th>
						<th scope="col" class="text-right">{t('stats.indexers.success')}</th>
						<th scope="col" class="text-right">{t('stats.indexers.failed')}</th>
						<th scope="col" class="text-right">{t('stats.indexers.median')}</th>
					{/snippet}
					{#each indexers?.indexers ?? [] as indexer (indexer.name)}
						{@const finished = indexer.succeeded + indexer.failed}
						<tr>
							<th scope="row">{indexer.name || t('stats.indexers.unknown')}</th>
							<td class="text-right tabular-nums">{count(indexer.downloads)}</td>
							<td class="text-right tabular-nums">
								{finished ? formatShare(indexer.succeeded / finished, i18n.locale) : '–'}
							</td>
							<td class="text-right tabular-nums">{count(indexer.failed)}</td>
							<td class="text-right whitespace-nowrap tabular-nums">
								{duration(indexer.median_seconds)}
							</td>
						</tr>
					{/each}
				</DataTable>
			{/if}
		</section>

		<section aria-labelledby="stats-storage" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-storage" class="font-semibold">{t('stats.storage.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.storage.text')}</p>
			</div>
			{#if storage.used_bytes === null || storage.total_bytes === null}
				<p class="text-sm text-fg-muted">{t('stats.storage.nothing')}</p>
			{:else}
				<div class="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:max-w-3xl">
					<StatTile
						label={t('stats.storage.used')}
						value={size(storage.used_bytes)}
						aside={t('stats.library.share', {
							percent: formatShare(storage.used_bytes / storage.total_bytes, i18n.locale),
							total: size(storage.total_bytes)
						})}
						hint={t('stats.storage.library', { size: size(storage.library_bytes ?? 0) })}
					/>
					<StatTile label={t('stats.storage.growth')} value={growth} />
					<StatTile label={t('stats.storage.full')} value={full.value} hint={full.hint} />
				</div>
				<div class="rounded-lg border border-border bg-surface-raised p-4">
					<StackedColumns
						title={t('stats.storage.chart')}
						columns={filled}
						series={[{ key: 'used', label: t('stats.storage.used'), mark: 'bg-chart-1' }]}
						format={size}
						scale={byteTop}
					/>
				</div>
				<p class="text-xs text-fg-muted">
					{storage.since
						? t('stats.storage.since', { date: formatDate(storage.since, i18n.locale) })
						: ''}
				</p>
			{/if}
		</section>
	</div>
{/if}
