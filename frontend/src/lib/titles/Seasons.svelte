<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { listEpisodes, type Episode, type Season } from '#lib/api/titles.ts';
	import DataTable from '#lib/components/DataTable.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDate } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { ChevronRight } from '@lucide/svelte';
	import { episodeWord, episodeWords } from './episodes.ts';
	import { episodeCode, statusLabel, statusTone } from './status.ts';

	/**
	 * The seasons of a series with their numbers. A season opens to its episodes, which come
	 * straight from Sonarr (Filmarr keeps only the counts).
	 */
	let { titleId, seasons }: { titleId: number; seasons: readonly Season[] } = $props();

	let open = $state<number | null>(null);
	let episodes = $state<Record<number, Episode[]>>({});
	let failed = $state<Record<number, string>>({});
	let loading = $state<number | null>(null);

	async function toggle(season: number): Promise<void> {
		if (open === season) {
			open = null;
			return;
		}
		open = season;
		if (episodes[season]) return;
		loading = season;
		try {
			episodes[season] = await listEpisodes(titleId, season);
			delete failed[season];
		} catch (cause) {
			const error = cause instanceof ApiError ? cause : new ApiError(null);
			failed[season] =
				error.status === 409
					? t('titles.seasons.noSonarr')
					: (problemOf(error).message ?? t('titles.seasons.failed'));
		} finally {
			loading = null;
		}
	}

	// Specials (season 0) last, as Sonarr shows them.
	const ordered = $derived(
		[...seasons].sort(
			(a, b) =>
				(a.season_number === 0 ? 1 : 0) - (b.season_number === 0 ? 1 : 0) ||
				a.season_number - b.season_number
		)
	);
</script>

<DataTable label={t('titles.seasons.title')}>
	{#snippet head()}
		<th>{t('titles.seasons.season')}</th>
		<th>{t('titles.seasons.status')}</th>
		<th>{t('titles.seasons.files')}</th>
		<th>{t('titles.seasons.library')}</th>
		<th>{t('titles.seasons.next')}</th>
	{/snippet}
	{#each ordered as season (season.season_number)}
		<tr>
			<td class="whitespace-nowrap">
				<button
					type="button"
					class="inline-flex items-center gap-1 font-medium hover:underline"
					aria-expanded={open === season.season_number}
					title={t('titles.seasons.episodes')}
					onclick={() => toggle(season.season_number)}
				>
					<ChevronRight
						class={[
							'size-4 text-fg-muted transition-transform',
							open === season.season_number && 'rotate-90'
						]}
						aria-hidden="true"
					/>
					{season.season_number === 0
						? t('titles.seasons.specials')
						: t('titles.seasons.number', { number: season.season_number })}
				</button>
			</td>
			<td>
				<StatusBadge
					label={t(season.monitored ? statusLabel[season.status] : 'titles.status.unmonitored')}
					tone={season.monitored ? statusTone[season.status] : 'muted'}
				/>
			</td>
			<td class="whitespace-nowrap tabular-nums">
				{t('titles.episodes', { files: season.files, episodes: season.episodes })}
				{#if season.downloading > 0}
					<span class="text-info">
						· {t('titles.seasons.loading', { count: season.downloading })}</span
					>
				{/if}
				{#if season.subtitles_missing > 0}
					<span class="text-fg-muted">
						· {t('titles.seasons.noSubtitles', { count: season.subtitles_missing })}</span
					>
				{/if}
			</td>
			<td class="whitespace-nowrap tabular-nums">{season.in_library}</td>
			<td class="whitespace-nowrap text-fg-muted">
				{season.next_airing ? formatDate(season.next_airing, i18n.locale) : '–'}
			</td>
		</tr>
		{#if open === season.season_number}
			<tr>
				<td colspan="5" class="bg-surface-sunken">
					{#if loading === season.season_number}
						<p class="text-fg-muted">{t('common.loading')}</p>
					{:else if failed[season.season_number]}
						<p class="text-danger">{failed[season.season_number]}</p>
					{:else if episodes[season.season_number]?.length === 0}
						<p class="text-fg-muted">{t('titles.seasons.noEpisodes')}</p>
					{:else if episodes[season.season_number]}
						<ul class="grid gap-1.5">
							{#each episodes[season.season_number] as episode (episode.episode_number)}
								{@const word = episodeWords[episodeWord(episode)]}
								<li class="flex flex-wrap items-center gap-x-3 gap-y-1">
									<span class="w-16 font-mono text-xs text-fg-muted"
										>{episodeCode(episode.season_number, episode.episode_number)}</span
									>
									<span class="min-w-0 flex-1">{episode.name ?? '–'}</span>
									{#if episode.air_date}
										<span class="text-xs text-fg-muted"
											>{formatDate(episode.aired_at ?? episode.air_date, i18n.locale)}</span
										>
									{/if}
									<span class="flex w-32 justify-end"
										><StatusBadge label={t(word.label)} tone={word.tone} /></span
									>
								</li>
							{/each}
						</ul>
					{/if}
				</td>
			</tr>
		{/if}
	{/each}
</DataTable>
