<script lang="ts">
	import { getPeopleStats, type PeopleStats, type StatsPeriod } from '#lib/api/stats.ts';
	import DataTable from '#lib/components/DataTable.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDate, formatPercent, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import OutdatedHint from '#lib/playback/OutdatedHint.svelte';
	import ChartColumn from '@lucide/svelte/icons/chart-column';
	import StatTile from './StatTile.svelte';
	import { formatCount } from './figures.ts';
	import { convertedShare, mostly, reasonKey, watchParts } from './people.ts';

	// Who watched how long, what it cost the server and the line, and whose requests take how
	// much room. Names: only admins reach this tab.
	let { period, zone }: { period: StatsPeriod; zone: string } = $props();

	let numbers = $state<PeopleStats | null>(null);
	let failed = $state(false);
	/** Only the newest answer counts when the period changes quickly. */
	let asked = 0;

	async function load(chosen: StatsPeriod): Promise<void> {
		const ticket = ++asked;
		try {
			const next = await getPeopleStats(chosen, zone);
			if (ticket !== asked) return;
			numbers = next;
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
			events: ['request.', 'title.'],
			sources: ['playback.activity', 'playback.states']
		});
	});

	const count = (value: number): string => formatCount(value, i18n.locale);
	const size = (value: number): string => formatBytes(value, i18n.locale);
	const percent = (value: number): string => formatPercent(value, i18n.locale);
	const named = (name: string | null): string => name ?? t('stats.people.unnamed');
	const watched = (seconds: number): string =>
		watchParts(seconds)
			.map((part) => t(part.key, { count: count(part.count) }))
			.join(' ');

	function kind(movies: number, episodes: number): string {
		const found = mostly(movies, episodes);
		if (!found) return '–';
		const key = found.kind === 'series' ? 'stats.people.mostlySeries' : 'stats.people.mostlyMovies';
		return t(key, { share: percent(found.share) });
	}

	const shares = $derived.by(() => {
		if (!numbers) return null;
		const { direct, audio, video } = numbers.methods;
		const total = direct + audio + video;
		if (total === 0) return null;
		return { direct: direct / total, audio: audio / total, video: video / total };
	});
	const stale = $derived(numbers !== null && numbers.period !== period);
</script>

{#if failed && !numbers}
	<EmptyState icon={ChartColumn} text={t('stats.error')}>
		<button type="button" class={button.secondary} onclick={() => load(period)}
			>{t('common.retry')}</button
		>
	</EmptyState>
{:else if !numbers}
	<p class="text-sm text-fg-muted">{t('common.loading')}</p>
{:else}
	<div class={['grid grid-cols-[minmax(0,1fr)] gap-10 transition-opacity', stale && 'opacity-60']}>
		<OutdatedHint outdated={numbers.outdated} readAt={numbers.watched_read_at} />

		<section aria-labelledby="stats-watchtime" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-watchtime" class="font-semibold">{t('stats.people.time.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.people.time.text')}</p>
			</div>
			{#if numbers.viewers.length === 0}
				<p class="text-sm text-fg-muted">{t('stats.people.nothing')}</p>
			{:else}
				<DataTable label={t('stats.people.time.title')}>
					{#snippet head()}
						<th scope="col">{t('stats.people.person')}</th>
						<th scope="col" class="text-right">{t('stats.people.time')}</th>
						<th scope="col">{t('stats.people.mostly')}</th>
						<th scope="col">{t('stats.people.last')}</th>
						<th scope="col" class="text-right">{t('stats.people.data')}</th>
						<th scope="col" class="text-right">{t('stats.people.away')}</th>
					{/snippet}
					{#each numbers?.viewers ?? [] as viewer (viewer.name)}
						<tr>
							<th scope="row">{named(viewer.name)}</th>
							<td class="text-right whitespace-nowrap tabular-nums">
								{watched(viewer.movie_seconds + viewer.episode_seconds)}
							</td>
							<td class="whitespace-nowrap">
								{kind(viewer.movie_seconds, viewer.episode_seconds)}
							</td>
							<td class="whitespace-nowrap">
								{viewer.last_at ? formatRelative(viewer.last_at, i18n.locale) : '–'}
							</td>
							<td class="text-right whitespace-nowrap tabular-nums">
								{viewer.bytes ? size(viewer.bytes) : '–'}
							</td>
							<td class="text-right whitespace-nowrap tabular-nums">
								{viewer.bytes ? percent(viewer.remote_bytes / viewer.bytes) : '–'}
							</td>
						</tr>
					{/each}
				</DataTable>
				<p class="text-xs text-fg-muted">
					{numbers.measured_since
						? t('stats.people.since', {
								date: formatDate(numbers.measured_since, i18n.locale)
							})
						: t('stats.people.notYet')}
				</p>
			{/if}
		</section>

		<section aria-labelledby="stats-methods" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-methods" class="font-semibold">{t('stats.people.methods.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.people.methods.text')}</p>
			</div>
			{#if !shares}
				<p class="text-sm text-fg-muted">{t('stats.people.nothing')}</p>
			{:else}
				<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
					<StatTile label={t('stats.people.direct')} value={percent(shares.direct)} />
					<StatTile label={t('stats.people.audioOnly')} value={percent(shares.audio)} />
					<StatTile label={t('stats.people.video')} value={percent(shares.video)} />
					<StatTile
						label={t('stats.people.reason')}
						value={numbers.reason ? t(reasonKey(numbers.reason)) : '–'}
					/>
				</div>
				{#if numbers.devices.length > 0}
					<DataTable label={t('stats.people.devices')}>
						{#snippet head()}
							<th scope="col">{t('stats.people.person')}</th>
							<th scope="col">{t('stats.people.device')}</th>
							<th scope="col" class="text-right">{t('stats.people.converted')}</th>
							<th scope="col">{t('stats.people.what')}</th>
							<th scope="col">{t('stats.people.reason')}</th>
						{/snippet}
						{#each numbers?.devices ?? [] as device (`${device.name}|${device.device}|${device.client}`)}
							{@const share = convertedShare(device.methods)}
							<tr>
								<th scope="row">{named(device.name)}</th>
								<td>
									{[device.device, device.client].filter(Boolean).join(' · ') || '–'}
								</td>
								<td class="text-right whitespace-nowrap tabular-nums">
									{share === null ? '–' : percent(share)}
								</td>
								<td class="whitespace-nowrap">
									{t(device.methods.video ? 'stats.people.video' : 'stats.people.audioOnly')}
								</td>
								<td>{device.reason ? t(reasonKey(device.reason)) : '–'}</td>
							</tr>
						{/each}
					</DataTable>
				{/if}
			{/if}
		</section>

		<section aria-labelledby="stats-room" class="grid grid-cols-[minmax(0,1fr)] gap-4">
			<div>
				<h2 id="stats-room" class="font-semibold">{t('stats.people.room.title')}</h2>
				<p class="mt-0.5 text-sm text-fg-muted">{t('stats.people.room.text')}</p>
			</div>
			{#if numbers.room.length === 0}
				<p class="text-sm text-fg-muted">{t('stats.people.room.nothing')}</p>
			{:else}
				<DataTable label={t('stats.people.room.title')}>
					{#snippet head()}
						<th scope="col">{t('stats.people.person')}</th>
						<th scope="col" class="text-right">{t('stats.people.room.titles')}</th>
						<th scope="col" class="text-right">{t('stats.people.room.size')}</th>
						<th scope="col" class="text-right">{t('stats.people.room.unwatched')}</th>
					{/snippet}
					{#each numbers?.room ?? [] as room (room.name)}
						<tr>
							<th scope="row">{named(room.name)}</th>
							<td class="text-right tabular-nums">{count(room.titles)}</td>
							<td class="text-right whitespace-nowrap tabular-nums">{size(room.size_bytes)}</td>
							<td class="text-right whitespace-nowrap tabular-nums">
								{room.unwatched_titles
									? t('stats.people.room.unwatchedValue', {
											size: size(room.unwatched_bytes),
											count: count(room.unwatched_titles)
										})
									: '–'}
							</td>
						</tr>
					{/each}
				</DataTable>
			{/if}
		</section>
	</div>
{/if}
