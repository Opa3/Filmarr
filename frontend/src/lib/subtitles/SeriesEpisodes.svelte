<script lang="ts">
	import {
		listEpisodeGaps,
		searchMissing,
		subtitleFailureOf,
		type EpisodeGap,
		type SubtitleSearch
	} from '#lib/api/subtitles.ts';
	import { button } from '#lib/components/classes.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import HitPicker from './HitPicker.svelte';
	import Languages from './Languages.svelte';
	import { episodeCode, languageText, searchedTexts, subtitleFailureText } from './words.ts';

	/**
	 * The episodes of a series that miss subtitles, by season, asked live from Bazarr. A season
	 * or one episode is searched by its button; for one episode the hits can be chosen by hand.
	 */
	let {
		seriesId,
		onchange
	}: {
		/** The series in Sonarr. */
		seriesId: number;
		/** After an order: the list of the page may change. */
		onchange: () => void;
	} = $props();

	let episodes = $state<EpisodeGap[] | null>(null);
	let problem = $state<Text | null>(null);
	let notices = $state<Text[]>([]);
	let busy = $state<string | null>(null);
	/** The episode whose hits are shown. */
	let picking = $state<number | null>(null);

	const variants = $derived({
		forced: t('subtitles.variant.forced'),
		hi: t('subtitles.variant.hi')
	});

	const seasons = $derived.by(() => {
		const groups: { season: number; items: EpisodeGap[] }[] = [];
		for (const episode of episodes ?? []) {
			const group = groups.find((item) => item.season === episode.season);
			if (group) group.items.push(episode);
			else groups.push({ season: episode.season, items: [episode] });
		}
		return groups;
	});

	async function load(id: number): Promise<void> {
		try {
			episodes = await listEpisodeGaps(id);
			problem = null;
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		}
	}

	$effect(() => {
		void load(seriesId);
	});

	async function search(key: string, order: Omit<SubtitleSearch, 'kind' | 'id'>): Promise<void> {
		busy = key;
		problem = null;
		notices = [];
		try {
			notices = searchedTexts(await searchMissing({ kind: 'series', id: seriesId, ...order }));
			onchange();
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		} finally {
			busy = null;
		}
	}

	function present(episode: EpisodeGap): string {
		return episode.present.map((label) => languageText(label, i18n.locale, variants)).join(', ');
	}
</script>

<div class="grid min-w-0 gap-3">
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
	{/if}
	{#each notices as notice (notice.key)}
		<p class="text-sm text-fg-muted" role="status">{t(notice.key, notice.params)}</p>
	{/each}

	{#if episodes === null && !problem}
		<p class="text-sm text-fg-muted" role="status">{t('subtitles.episodes.loading')}</p>
	{:else if episodes !== null && episodes.length === 0}
		<p class="text-sm text-fg-muted">{t('subtitles.episodes.none')}</p>
	{/if}

	{#each seasons as { season, items } (season)}
		<section class="grid min-w-0 gap-1.5" aria-label={t('subtitles.episodes.season', { season })}>
			<header class="flex flex-wrap items-center justify-between gap-2">
				<h4 class="text-xs font-semibold tracking-wide text-fg-muted uppercase">
					{t('subtitles.episodes.season', { season })}
				</h4>
				<button
					type="button"
					class={button.smallQuiet}
					disabled={busy !== null}
					onclick={() => search(`season:${season}`, { season })}
					>{busy === `season:${season}`
						? t('common.loading')
						: t('subtitles.episodes.searchSeason', { season })}</button
				>
			</header>
			<ul class="grid divide-y divide-border rounded-md border border-border bg-surface">
				{#each items as episode (episode.episode_id)}
					<li class="grid min-w-0 gap-2 px-3 py-2">
						<div class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5">
							<span class="text-xs font-semibold text-fg-muted tabular-nums"
								>{episodeCode(episode.season, episode.episode)}</span
							>
							<span class="min-w-0 flex-[1_1_10rem] truncate text-sm">{episode.title}</span>
							<Languages languages={episode.missing} label={t('subtitles.missing')} />
							<span class="ml-auto flex gap-1">
								<button
									type="button"
									class={button.smallSecondary}
									disabled={busy !== null}
									onclick={() =>
										search(`episode:${episode.episode_id}`, { episode_id: episode.episode_id })}
									>{busy === `episode:${episode.episode_id}`
										? t('common.loading')
										: t('subtitles.episodes.search')}</button
								>
								<button
									type="button"
									class={button.smallQuiet}
									aria-expanded={picking === episode.episode_id}
									title={t('subtitles.action.pick.hint')}
									onclick={() =>
										(picking = picking === episode.episode_id ? null : episode.episode_id)}
									>{picking === episode.episode_id
										? t('subtitles.action.close')
										: t('subtitles.action.pick')}</button
								>
							</span>
						</div>
						{#if episode.present.length > 0}
							<p class="text-xs text-fg-muted">
								{t('subtitles.episodes.present', { list: present(episode) })}
							</p>
						{/if}
						{#if picking === episode.episode_id}
							<HitPicker target={{ kind: 'episode', id: episode.episode_id }} onpicked={onchange} />
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/each}
</div>
