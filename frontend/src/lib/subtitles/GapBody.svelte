<script lang="ts">
	import {
		searchMissing,
		subtitleFailureOf,
		type BazarrConnection,
		type SubtitleGap
	} from '#lib/api/subtitles.ts';
	import MoreMenu from '#lib/components/MoreMenu.svelte';
	import { access } from '#lib/auth/access.svelte.ts';
	import { button } from '#lib/components/classes.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { resolve } from '$app/paths';
	import { TriangleAlert } from '@lucide/svelte';
	import type { Snippet } from 'svelte';
	import { bazarrLink } from './filters.ts';
	import HitPicker from './HitPicker.svelte';
	import Languages from './Languages.svelte';
	import SeriesEpisodes from './SeriesEpisodes.svelte';
	import { languageText, searchedTexts, subtitleFailureText } from './words.ts';

	/**
	 * What a film or series misses: which languages, since when, for a series in which
	 * seasons, with the orders. Bazarr searches them by the button; a film's hits can be chosen
	 * by hand, a series opens its episodes. A row of the page "Untertitel" puts the poster and
	 * the name around it, the title page the card.
	 */
	let {
		gap,
		bazarr,
		onchange,
		poster,
		head
	}: {
		gap: SubtitleGap;
		bazarr: BazarrConnection | null;
		/** After an order: the list may change. */
		onchange: () => void;
		/** At the left; the rest below the head is indented to it on wider screens. */
		poster?: Snippet;
		/** The first line, above the languages. */
		head?: Snippet;
	} = $props();

	let open = $state(false);
	let busy = $state<string | null>(null);
	let notices = $state<Text[]>([]);
	let problem = $state<Text | null>(null);

	const variants = $derived({
		forced: t('subtitles.variant.forced'),
		hi: t('subtitles.variant.hi')
	});
	const name = $derived(
		gap.title?.year ? `${gap.title.name} (${gap.title.year})` : (gap.title?.name ?? gap.name)
	);
	const isSeries = $derived(gap.kind === 'series');
	/** Below the poster's column: poster (2.5rem) and gap (0.75rem). */
	const indent = $derived(poster ? 'sm:pl-13' : '');

	async function search(key: string, language?: string): Promise<void> {
		busy = key;
		problem = null;
		notices = [];
		try {
			notices = searchedTexts(
				await searchMissing({ kind: gap.kind, id: gap.service_id, language })
			);
			onchange();
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		} finally {
			busy = null;
		}
	}
</script>

<div class="grid min-w-0 gap-3">
	<div class="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-2">
		{@render poster?.()}
		<div class="grid min-w-0 flex-[1_1_14rem] gap-1.5">
			{@render head?.()}
			<Languages languages={gap.missing} label={t('subtitles.missing')} />
			<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
				<time datetime={gap.since} title={formatDateTime(gap.since, i18n.locale)}
					>{t('subtitles.noticed', { time: formatRelative(gap.since, i18n.locale) })}</time
				>
				{#if isSeries && gap.episodes_missing > 0}
					<span>{t('subtitles.episodesMissing', { count: gap.episodes_missing })}</span>
				{/if}
				{#each gap.seasons as season (season.season)}
					<span>{t('subtitles.season', { season: season.season, count: season.episodes })}</span>
				{/each}
				{#if gap.problem_id !== null}
					<a
						href="{resolve('/problems')}#intervention-{gap.problem_id}"
						class="inline-flex items-center gap-1 font-semibold text-warn hover:underline"
					>
						<TriangleAlert class="size-3" aria-hidden="true" />{t('subtitles.intervention')}</a
					>
				{/if}
			</span>
			{#if !gap.title}
				<span class="text-xs text-fg-muted">{t('subtitles.unknownTitle')}</span>
			{/if}
		</div>
		{#if !access.readOnly}
			<div class="ml-auto flex shrink-0 items-center gap-1">
				<button
					type="button"
					class={button.smallSecondary}
					disabled={!bazarr || busy !== null}
					title={t('subtitles.action.search.hint')}
					onclick={() => search('all')}
					>{busy === 'all' ? t('common.loading') : t('subtitles.action.search')}</button
				>
				<button
					type="button"
					class={button.smallQuiet}
					disabled={!bazarr}
					aria-expanded={open}
					title={isSeries ? undefined : t('subtitles.action.pick.hint')}
					onclick={() => (open = !open)}
				>
					{#if isSeries}
						{open ? t('subtitles.action.episodesHide') : t('subtitles.action.episodes')}
					{:else}
						{open ? t('subtitles.action.close') : t('subtitles.action.pick')}
					{/if}
				</button>
				<MoreMenu label={t('subtitles.action.more', { name })}>
					{#snippet children(close)}
						{#each gap.missing as language (language)}
							<button
								type="button"
								class={[button.smallQuiet, 'text-left']}
								disabled={!bazarr || busy !== null}
								title={t('subtitles.action.only.hint')}
								onclick={() => {
									close();
									void search(`only:${language}`, language);
								}}
								>{t('subtitles.action.only', {
									language: languageText(language, i18n.locale, variants)
								})}</button
							>
						{/each}
						{#if bazarr}
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- a service outside Filmarr -->
							<a
								href={bazarrLink(bazarr.link_url, gap.kind, gap.service_id)}
								target="_blank"
								rel="external noreferrer"
								class={[button.smallQuiet, 'text-left']}
								onclick={close}>{t('subtitles.openBazarr')}</a
							>
						{/if}
					{/snippet}
				</MoreMenu>
			</div>
		{/if}
	</div>

	{#if problem}
		<p class={['text-sm text-danger', indent]} role="alert">{t(problem.key, problem.params)}</p>
	{/if}
	{#each notices as notice (notice.key)}
		<p class={['text-sm text-fg-muted', indent]} role="status">{t(notice.key, notice.params)}</p>
	{/each}

	{#if open && bazarr}
		<div class={['min-w-0', indent]}>
			{#if isSeries}
				<SeriesEpisodes seriesId={gap.service_id} {onchange} />
			{:else}
				<HitPicker target={{ kind: 'movie', id: gap.service_id }} onpicked={onchange} />
			{/if}
		</div>
	{/if}
</div>
