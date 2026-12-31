<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import {
		getDownloadStats,
		getLibraryStats,
		getRequestStats,
		getWatchStats,
		type DownloadStats,
		type KindStock,
		type LibraryStats,
		type Protocol,
		type RequestStats,
		type StatsPeriod,
		type StockGroup,
		type WatchStats,
		unlessRefused
	} from '#lib/api/stats.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDate, formatShare } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import BarList from '#lib/stats/BarList.svelte';
	import PeopleTab from '#lib/stats/PeopleTab.svelte';
	import PeriodSelect from '#lib/stats/PeriodSelect.svelte';
	import RequestSection from '#lib/stats/RequestSection.svelte';
	import StackedColumns from '#lib/stats/StackedColumns.svelte';
	import StatTile from '#lib/stats/StatTile.svelte';
	import StatsTabs from '#lib/stats/StatsTabs.svelte';
	import TechTab from '#lib/stats/TechTab.svelte';
	import WatchSection from '#lib/stats/WatchSection.svelte';
	import {
		bucketLong,
		bucketShort,
		byteTop,
		countTop,
		foldRows,
		formatCount,
		readPeriod,
		type BarRow,
		type Column,
		type Series
	} from '#lib/stats/figures.ts';
	import { readTab, statsSearch, type StatsTab } from '#lib/stats/tabs.ts';
	import { afterNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import ChartColumn from '@lucide/svelte/icons/chart-column';

	/** Quality rows shown before the rest is folded into one. */
	const ROWS = 8;
	/** What the numbers are counted from: the history of downloads, requests and arrivals. */
	const counted = ['release.', 'download.', 'title.', 'request.'] as const;
	/** Runs that read playbacks. Not the sessions: they run every 30 seconds. */
	const watched = ['playback.activity', 'playback.states'] as const;
	const countTitles: Record<StatsPeriod, MessageKey> = {
		days: 'stats.chart.count.days',
		weeks: 'stats.chart.count.weeks',
		months: 'stats.chart.count.months'
	};
	const sizeTitles: Record<StatsPeriod, MessageKey> = {
		days: 'stats.chart.size.days',
		weeks: 'stats.chart.size.weeks',
		months: 'stats.chart.size.months'
	};

	let period = $state<StatsPeriod>(readPeriod(addressParams()));
	let opened = $state<StatsTab>(readTab(addressParams()));
	/** People and technology name accounts and clients: admins only. */
	const tab = $derived<StatsTab>(access.readOnly ? 'overview' : opened);
	let library = $state<LibraryStats | null>(null);
	let downloads = $state<DownloadStats | null>(null);
	let requests = $state<RequestStats | null>(null);
	let watching = $state<WatchStats | null>(null);
	/** When the numbers were loaded, for how long a title is there. */
	let loadedAt = $state(Date.now());
	let failed = $state(false);
	/** Only the newest answer counts when the period changes quickly. */
	let asked = 0;

	const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

	function choose(next: StatsPeriod): void {
		period = next;
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/stats')}${statsSearch(tab, next)}`, { replace: true, shallow: true });
	}

	// A tab is a link: the page stays, so what it shows follows the address, however it changed
	// (a tab, the sidebar, back, the jump field).
	afterNavigate((navigation) => {
		if (navigation.type === 'enter') return;
		opened = readTab(addressParams());
		period = readPeriod(addressParams());
	});

	async function load(chosen: StatsPeriod): Promise<void> {
		const ticket = ++asked;
		try {
			const [stock, loaded, asks, plays] = await Promise.all([
				getLibraryStats(),
				getDownloadStats(chosen, zone),
				unlessRefused(getRequestStats(chosen, zone)),
				unlessRefused(getWatchStats(chosen, zone))
			]);
			if (ticket !== asked) return;
			library = stock;
			downloads = loaded;
			requests = asks;
			watching = plays;
			loadedAt = Date.now();
			failed = false;
		} catch {
			if (ticket !== asked) return;
			failed = true;
		}
	}

	$effect(() => {
		if (tab !== 'overview') return;
		const chosen = period;
		void load(chosen);
		return reloadOnLive(() => void load(chosen), { events: counted, sources: watched });
	});

	const films = $derived(library?.kinds.find((kind) => kind.kind === 'movie') ?? null);
	const series = $derived(library?.kinds.find((kind) => kind.kind === 'series') ?? null);
	/** The numbers of another period stay, faded, until the new ones are there. */
	const stale = $derived(downloads !== null && downloads.period !== period);

	function groupRows(kind: KindStock | null): BarRow[] {
		const rows = (kind?.groups ?? []).map((group: StockGroup): BarRow => ({
			key: group.name ?? '',
			label: group.name ?? t('stats.library.unnamed'),
			value: group.titles,
			display: formatCount(group.titles, i18n.locale),
			detail: formatBytes(group.size_bytes, i18n.locale)
		}));
		return foldRows(rows, ROWS, (rest) => {
			const titles = rest.reduce((sum, row) => sum + row.value, 0);
			const size = (kind?.groups ?? [])
				.slice(ROWS - 1)
				.reduce((sum, group) => sum + group.size_bytes, 0);
			return {
				key: '\u0000others',
				label: t('stats.library.others', { count: rest.length }),
				value: titles,
				display: formatCount(titles, i18n.locale),
				detail: formatBytes(size, i18n.locale)
			};
		});
	}

	const protocolSeries: Record<Protocol, Series> = $derived({
		usenet: { key: 'usenet', label: t('stats.downloads.usenet'), mark: 'bg-chart-1' },
		torrent: { key: 'torrent', label: t('stats.downloads.torrent'), mark: 'bg-chart-2' },
		unknown: { key: 'unknown', label: t('stats.downloads.unknown'), mark: 'bg-fg-faint' }
	});
	/** Usenet and Torrent always; "unknown" only when there is any, its colour stays its own. */
	const shown = $derived<Protocol[]>(
		downloads && downloads.grabbed.unknown.count > 0
			? ['usenet', 'torrent', 'unknown']
			: ['usenet', 'torrent']
	);

	function columns(numbers: DownloadStats, measure: 'count' | 'size_bytes'): Column[] {
		return numbers.buckets.map((bucket) => {
			const long = bucketLong(bucket.start, numbers.period, i18n.locale);
			return {
				key: bucket.start,
				short: bucketShort(bucket.start, numbers.period, i18n.locale),
				long: numbers.period === 'weeks' ? t('stats.chart.week', { date: long }) : long,
				values: shown.map((protocol) => bucket.grabbed[protocol][measure])
			};
		});
	}

	const counts = $derived(downloads ? columns(downloads, 'count') : []);
	const sizes = $derived(downloads ? columns(downloads, 'size_bytes') : []);
	const started = $derived(
		downloads
			? Object.values(downloads.grabbed).reduce(
					(sum, tally) => ({
						count: sum.count + tally.count,
						size_bytes: sum.size_bytes + tally.size_bytes
					}),
					{ count: 0, size_bytes: 0 }
				)
			: null
	);
	const count = (value: number): string => formatCount(value, i18n.locale);
	const size = (value: number): string => formatBytes(value, i18n.locale);
	const stored = $derived((films?.size_bytes ?? 0) + (series?.size_bytes ?? 0));

	/** "300,67 GB (5 %)", the share of the disks with the root folders; without it while unknown. */
	function sizeAndShare(kind: KindStock): string {
		if (kind.disk_bytes === null) return size(kind.size_bytes);
		return `${size(kind.size_bytes)} (${formatShare(kind.size_bytes / kind.disk_bytes, i18n.locale)})`;
	}
</script>

<PageHeader title={t('stats.title')} note={t('stats.note')} />

{#if !access.readOnly}
	<div class="mb-6 max-w-6xl uw:max-w-none">
		<StatsTabs {tab} {period} />
	</div>
{/if}

{#if tab !== 'overview'}
	<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-8 uw:max-w-none">
		<PeriodSelect
			{period}
			onchange={choose}
			note={t(tab === 'people' ? 'stats.people.periodNote' : 'stats.tech.periodNote')}
		/>
		{#if tab === 'people'}
			<PeopleTab {period} {zone} />
		{:else}
			<TechTab {period} {zone} />
		{/if}
	</div>
{:else if failed && !library}
	<EmptyState icon={ChartColumn} text={t('stats.error')}>
		<button type="button" class={button.secondary} onclick={() => load(period)}
			>{t('common.retry')}</button
		>
	</EmptyState>
{:else if !library || !downloads || !films || !series}
	<p class="text-sm text-fg-muted">{t('common.loading')}</p>
{:else}
	<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-10 uw:max-w-none">
		<section aria-labelledby="stats-library" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-library" class="font-semibold">{t('stats.library.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.library.text')}</p>
			</div>
			<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
				<StatTile
					label={t('stats.library.movies')}
					value={count(films.with_files)}
					hint={t('stats.library.moviesHint', { count: count(films.titles) })}
				/>
				<StatTile
					label={t('stats.library.series')}
					value={count(series.with_files)}
					hint={t('stats.library.seriesHint', { count: count(series.titles) })}
				/>
				<StatTile
					label={t('stats.library.episodes')}
					value={count(series.episode_files)}
					hint={t('stats.library.episodesHint')}
				/>
				<StatTile
					label={t('stats.library.size')}
					value={size(stored)}
					aside={library.disk_bytes === null
						? undefined
						: t('stats.library.share', {
								percent: formatShare(stored / library.disk_bytes, i18n.locale),
								total: size(library.disk_bytes)
							})}
					hint={t('stats.library.sizeHint', {
						movies: sizeAndShare(films),
						series: sizeAndShare(series)
					})}
				/>
			</div>
			<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-2">
				<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
					<figcaption class="text-sm font-semibold">{t('stats.library.byQuality')}</figcaption>
					<BarList rows={groupRows(films)} empty={t('stats.library.none')} />
				</figure>
				<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
					<figcaption class="grid gap-0.5">
						<span class="text-sm font-semibold">{t('stats.library.byProfile')}</span>
						<span class="text-xs text-fg-muted">{t('stats.library.profileNote')}</span>
					</figcaption>
					<BarList rows={groupRows(series)} empty={t('stats.library.none')} />
				</figure>
			</div>
		</section>

		<div class="border-t border-border pt-6">
			<PeriodSelect {period} onchange={choose} note={t('stats.periodNote')} />
		</div>

		<section aria-labelledby="stats-downloads" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-downloads" class="font-semibold">{t('stats.downloads.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.downloads.text')}</p>
			</div>
			<div
				class={['grid grid-cols-[minmax(0,1fr)] gap-4 transition-opacity', stale && 'opacity-60']}
			>
				<div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
					<StatTile
						label={t('stats.downloads.started')}
						value={count(started?.count ?? 0)}
						hint={size(started?.size_bytes ?? 0)}
					/>
					<StatTile
						label={t('stats.downloads.usenet')}
						value={count(downloads.grabbed.usenet.count)}
						hint={size(downloads.grabbed.usenet.size_bytes)}
					/>
					<StatTile
						label={t('stats.downloads.torrent')}
						value={count(downloads.grabbed.torrent.count)}
						hint={size(downloads.grabbed.torrent.size_bytes)}
					/>
					<StatTile label={t('stats.downloads.imported')} value={count(downloads.imported)} />
					<StatTile label={t('stats.downloads.failed')} value={count(downloads.failed)} />
				</div>
				<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-2">
					<div class="rounded-lg border border-border bg-surface-raised p-4">
						<StackedColumns
							title={t(countTitles[downloads.period])}
							columns={counts}
							series={shown.map((protocol) => protocolSeries[protocol])}
							format={count}
							scale={countTop}
						/>
					</div>
					<div class="rounded-lg border border-border bg-surface-raised p-4">
						<StackedColumns
							title={t(sizeTitles[downloads.period])}
							columns={sizes}
							series={shown.map((protocol) => protocolSeries[protocol])}
							format={size}
							scale={byteTop}
						/>
					</div>
				</div>
				<p class="text-xs text-fg-muted">
					{downloads.since
						? t('stats.downloads.since', { date: formatDate(downloads.since, i18n.locale) })
						: t('stats.downloads.nothingYet')}
				</p>
			</div>
		</section>

		<div
			class={['grid grid-cols-[minmax(0,1fr)] gap-10 transition-opacity', stale && 'opacity-60']}
		>
			<!-- Left out where the server refuses them (403). -->
			{#if requests}
				<RequestSection numbers={requests} />
			{/if}
			{#if watching}
				<WatchSection numbers={watching} now={loadedAt} />
			{/if}
		</div>
	</div>
{/if}
