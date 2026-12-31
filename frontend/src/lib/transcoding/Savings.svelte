<script lang="ts">
	import type { StatsPeriod } from '#lib/api/stats.ts';
	import { getSavingsStats, type SavedTally, type SavingsStats } from '#lib/api/transcoding.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button } from '#lib/components/classes.ts';
	import { durationParts, formatBytes, formatDate, formatShare } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import BarList from '#lib/stats/BarList.svelte';
	import StackedColumns from '#lib/stats/StackedColumns.svelte';
	import StatTile from '#lib/stats/StatTile.svelte';
	import {
		bucketLong,
		bucketShort,
		byteTop,
		type BarRow,
		type Column,
		type Series
	} from '#lib/stats/figures.ts';
	import { resolve } from '$app/paths';
	import { ChartColumn } from '@lucide/svelte';
	import { average, roomForFilms, runningTotals, savedBytes, smallerShare } from './savings.ts';

	/**
	 * What converting has gained (docs/verkleinern.md): the numbers, how they grew over time and
	 * the files that gained the most.
	 */
	let { period, onperiod }: { period: StatsPeriod; onperiod: (next: StatsPeriod) => void } =
		$props();

	const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

	let numbers = $state<SavingsStats | null>(null);
	let failed = $state(false);
	/** Per period, or added up to the total. */
	let mode = $state<'period' | 'total'>('period');
	/** Only the newest answer counts when the period changes quickly. */
	let asked = 0;

	async function load(chosen: StatsPeriod): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await getSavingsStats(chosen, zone);
			if (ticket !== asked) return;
			numbers = found;
			failed = false;
		} catch {
			if (ticket === asked) failed = true;
		}
	}

	$effect(() => {
		const chosen = period;
		void load(chosen);
		return reloadOnLive(() => void load(chosen), { events: ['transcoding.'] });
	});

	const size = (value: number): string => formatBytes(value, i18n.locale);
	const duration = (seconds: number): string =>
		durationParts(Math.max(60, Math.round(seconds / 60) * 60))
			.map((part) => t(part.key, { count: part.count }))
			.join(' ');

	const series = $derived<Series[]>([
		{ key: 'films', label: t('transcoding.stats.films'), mark: 'bg-chart-1' },
		{ key: 'episodes', label: t('transcoding.stats.episodes'), mark: 'bg-chart-2' }
	]);

	const columns = $derived.by((): Column[] => {
		const current = numbers;
		if (!current) return [];
		const values = mode === 'total' ? runningTotals(current) : current.buckets;
		return current.buckets.map((bucket, index) => {
			const long = bucketLong(bucket.start, current.period, i18n.locale);
			return {
				key: bucket.start,
				short: bucketShort(bucket.start, current.period, i18n.locale),
				long: current.period === 'weeks' ? t('stats.chart.week', { date: long }) : long,
				values: [values[index].films, values[index].episodes]
			};
		});
	});

	/** How long one file takes: films where there are any, else episodes. */
	const pace = $derived.by(() => {
		if (!numbers) return null;
		const timed = (tally: SavedTally) => (tally.timed > 0 ? tally.seconds / tally.timed : null);
		const film = timed(numbers.films);
		if (film !== null) return { key: 'transcoding.stats.timePerFilm' as const, seconds: film };
		const episode = timed(numbers.episodes);
		if (episode === null) return null;
		return { key: 'transcoding.stats.timePerEpisode' as const, seconds: episode };
	});

	const largest = $derived(
		(numbers?.largest ?? []).map((file, index): BarRow => {
			const saved = file.before_bytes - file.after_bytes;
			return {
				key: `${index}:${file.name}:${file.label}`,
				label: file.label ? `${file.name} ${file.label}` : file.name,
				value: saved,
				display: size(saved),
				detail: t('transcoding.stats.fromTo', {
					before: size(file.before_bytes),
					after: size(file.after_bytes),
					share: formatShare(saved / file.before_bytes, i18n.locale)
				}),
				href:
					file.title_id === null
						? undefined
						: resolve('/titles/[id]', { id: String(file.title_id) })
			};
		})
	);

	const converted = $derived(numbers ? numbers.films.files + numbers.episodes.files : 0);
	const saved = $derived(numbers ? savedBytes(numbers.films) + savedBytes(numbers.episodes) : 0);
	const room = $derived(numbers ? roomForFilms(numbers) : null);
	const share = $derived(numbers ? smallerShare(numbers) : null);
	const withEncoder = $derived(numbers ? numbers.gpu_files + numbers.cpu_files : 0);
	/** The numbers of another period stay, faded, until the new ones are there. */
	const stale = $derived(numbers !== null && numbers.period !== period);
</script>

{#if !numbers}
	{#if failed}
		<EmptyState icon={ChartColumn} text={t('transcoding.stats.error')}>
			<button type="button" class={button.secondary} onclick={() => load(period)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{/if}
{:else if converted === 0}
	<EmptyState
		icon={ChartColumn}
		title={t('transcoding.stats.empty.title')}
		text={t('transcoding.stats.empty.text')}
	/>
{:else}
	<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none">
		<div class="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
			<StatTile
				label={t('transcoding.stats.saved')}
				value={size(saved)}
				hint={room !== null
					? t('transcoding.stats.room', { count: room })
					: numbers.since
						? t('transcoding.stats.since', { date: formatDate(numbers.since, i18n.locale) })
						: undefined}
			/>
			{#if share !== null}
				<StatTile
					label={t('transcoding.stats.smaller')}
					value={formatShare(share, i18n.locale)}
					hint={t('transcoding.stats.sizes', {
						before: size(numbers.films.before_bytes + numbers.episodes.before_bytes),
						after: size(numbers.films.after_bytes + numbers.episodes.after_bytes)
					})}
				/>
			{/if}
			{#if numbers.films.files > 0}
				<StatTile
					label={t('transcoding.stats.perFilm')}
					value={size(average(numbers.films) ?? 0)}
					hint={t('transcoding.stats.filmCount', { count: numbers.films.files })}
				/>
			{/if}
			{#if numbers.episodes.files > 0}
				<StatTile
					label={t('transcoding.stats.perEpisode')}
					value={size(average(numbers.episodes) ?? 0)}
					hint={t('transcoding.stats.episodeCount', { count: numbers.episodes.files })}
				/>
			{/if}
			{#if numbers.expected_bytes !== null}
				<StatTile
					label={t('transcoding.stats.expected')}
					value={size(numbers.expected_bytes)}
					hint={t('transcoding.stats.openCount', { count: numbers.open_files })}
				/>
			{/if}
			{#if pace}
				<StatTile
					label={t(pace.key)}
					value={duration(pace.seconds)}
					hint={numbers.speed === null
						? undefined
						: t('transcoding.stats.speed', {
								speed: new Intl.NumberFormat(i18n.locale, {
									maximumFractionDigits: 1
								}).format(numbers.speed)
							})}
				/>
			{/if}
			{#if withEncoder > 0}
				<StatTile
					label={t('transcoding.stats.gpu')}
					value={t('transcoding.stats.gpuValue', { gpu: numbers.gpu_files, total: withEncoder })}
					hint={numbers.cpu_files === 0
						? t('transcoding.stats.gpuAll')
						: t('transcoding.stats.gpuRest')}
				/>
			{/if}
		</div>

		<Card title={t('transcoding.stats.history')}>
			<div class="flex flex-wrap gap-4">
				<div class="w-full max-w-sm">
					<Segmented
						label={t('stats.period')}
						value={period}
						options={[
							{ value: 'days', label: t('stats.period.days') },
							{ value: 'weeks', label: t('stats.period.weeks') },
							{ value: 'months', label: t('stats.period.months') }
						]}
						onchange={onperiod}
					/>
				</div>
				<div class="w-full max-w-sm">
					<Segmented
						label={t('transcoding.stats.mode')}
						value={mode}
						options={[
							{ value: 'period', label: t(`transcoding.stats.mode.${period}`) },
							{ value: 'total', label: t('transcoding.stats.mode.total') }
						]}
						onchange={(value) => (mode = value)}
					/>
				</div>
			</div>
			<div class={['min-w-0 transition-opacity', stale && 'opacity-60']}>
				<StackedColumns
					title={mode === 'total'
						? t('transcoding.stats.chart.total')
						: t(`transcoding.stats.chart.${numbers.period}`)}
					{columns}
					{series}
					format={size}
					scale={byteTop}
				/>
			</div>
		</Card>

		<Card title={t('transcoding.stats.largest')}>
			<BarList rows={largest} empty={t('transcoding.stats.empty.title')} />
		</Card>
	</div>
{/if}
