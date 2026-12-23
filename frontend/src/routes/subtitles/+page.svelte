<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import { listGaps, type GapPage, type SubtitleGap } from '#lib/api/subtitles.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import BazarrPanel from '#lib/subtitles/BazarrPanel.svelte';
	import GapRow from '#lib/subtitles/GapRow.svelte';
	import {
		gapFilterSearch,
		gapSorts,
		isGapFiltered,
		noGapFilters,
		readGapFilters,
		toGapQuery,
		type GapFilters
	} from '#lib/subtitles/filters.ts';
	import { languageText } from '#lib/subtitles/words.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { untrack } from 'svelte';
	import { CircleCheck, RefreshCw, SearchX, Unplug } from '@lucide/svelte';

	/**
	 * "Untertitel" (FP-16): the films and series Bazarr misses subtitles for, the longest
	 * missing first, with the orders to search them or to choose a hit by hand; beside it
	 * Bazarr's providers and queue. Every filter stays in the address.
	 */
	const PAGE_SIZE = 50;
	/** How long typing in the search waits before it asks. */
	const TYPING = 300;
	/** What changes the list: arrived subtitles, the interventions and the orders. */
	const EVENTS = [
		'subtitles.',
		'problem.',
		'action.subtitles_searched',
		'action.subtitle_downloaded',
		'action.subtitle_providers_reset'
	];

	let filters = $state<GapFilters>(readGapFilters(addressParams()));
	let found = $state<GapPage | null>(null);
	let items = $state<SubtitleGap[] | null>(null);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Raised after an order, so Bazarr's queue beside the list is asked again. */
	let orders = $state(0);
	let typing: ReturnType<typeof setTimeout> | null = null;
	let asked = 0;

	function change(next: Partial<GapFilters>): void {
		filters = { ...filters, ...next };
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/subtitles')}${gapFilterSearch(filters)}`, {
			replace: true,
			shallow: true
		});
	}

	function type(q: string): void {
		if (typing !== null) clearTimeout(typing);
		typing = setTimeout(() => {
			typing = null;
			change({ q });
		}, TYPING);
	}

	async function load(current: GapFilters, count = PAGE_SIZE): Promise<void> {
		const ticket = ++asked;
		try {
			const next = await listGaps(toGapQuery(current, count));
			if (ticket !== asked) return;
			found = next;
			items = next.items;
			error = null;
		} catch (cause) {
			if (ticket !== asked) return;
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	async function more(): Promise<void> {
		if (!items) return;
		loadingMore = true;
		const ticket = asked;
		try {
			const next = await listGaps(toGapQuery(filters, PAGE_SIZE, items.length));
			if (ticket !== asked) return;
			found = next;
			items = [...items, ...next.items];
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingMore = false;
		}
	}

	$effect(() => {
		const current = filters;
		void load(current);
		// Searched, loaded or noticed by Bazarr's next run: the same rows again, also more ones.
		return reloadOnLive(
			() =>
				void load(
					current,
					untrack(() => Math.max(items?.length ?? 0, PAGE_SIZE))
				),
			{ events: EVENTS, sources: ['bazarr.subtitles'] }
		);
	});

	const sortLabels = {
		since: 'subtitles.sort.since',
		name: 'subtitles.sort.name'
	} as const;
	const variants = $derived({
		forced: t('subtitles.variant.forced'),
		hi: t('subtitles.variant.hi')
	});
	/** A language from the address that nothing misses (any more). */
	const unknownLanguage = $derived(
		filters.language !== '' &&
			!(found?.languages ?? []).some((entry) => entry.language === filters.language)
	);
	const noBazarr = $derived(found !== null && found.bazarr === null);
</script>

<PageHeader
	title={t('subtitles.title')}
	note={found
		? t('subtitles.count', {
				movies: found.movies,
				series: found.series,
				episodes: found.episodes
			})
		: undefined}
>
	{#snippet actions()}
		{#if found?.bazarr}
			<button
				type="button"
				class={[button.quiet, 'inline-flex items-center gap-1.5']}
				onclick={() => {
					orders += 1;
					void load(filters, Math.max(items?.length ?? 0, PAGE_SIZE));
				}}
			>
				<RefreshCw class="size-3.5" aria-hidden="true" />
				{t('subtitles.bazarr.reload')}
			</button>
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- a service outside Filmarr -->
			<a
				href={found.bazarr.link_url}
				class={button.secondary}
				target="_blank"
				rel="external noreferrer">{t('subtitles.openBazarr')}</a
			>
		{/if}
	{/snippet}
</PageHeader>

<div class="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]">
	<div class="grid min-w-0 content-start gap-5">
		{#if noBazarr}
			<EmptyState
				icon={Unplug}
				title={t('subtitles.noBazarr.title')}
				text={t('subtitles.noBazarr.text')}
			>
				<a href={resolve('/settings/connections')} class={button.secondary}
					>{t('subtitles.noBazarr.link')}</a
				>
			</EmptyState>
		{/if}

		<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
			<label class="grid min-w-0 flex-[1_1_12rem] gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('subtitles.search')}</span>
				<input
					type="search"
					class={[input, 'h-10']}
					value={filters.q}
					placeholder={t('subtitles.search.placeholder')}
					oninput={(event) => type(event.currentTarget.value)}
				/>
			</label>
			<div class="w-64 max-w-full">
				<Segmented
					label={t('subtitles.kind')}
					value={filters.kind}
					options={[
						{ value: 'all', label: t('subtitles.kind.all') },
						{ value: 'movie', label: t('subtitles.kind.movie') },
						{ value: 'series', label: t('subtitles.kind.series') }
					]}
					onchange={(kind) => change({ kind })}
				/>
			</div>
			<label class="grid gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('subtitles.language')}</span>
				<select
					class={[input, 'h-10']}
					value={filters.language}
					onchange={(event) => change({ language: event.currentTarget.value })}
				>
					<option value="">{t('subtitles.language.all')}</option>
					{#each found?.languages ?? [] as entry (entry.language)}
						<option value={entry.language}
							>{t('subtitles.language.count', {
								language: languageText(entry.language, i18n.locale, variants),
								count: entry.titles
							})}</option
						>
					{/each}
					{#if unknownLanguage}
						<option value={filters.language}
							>{languageText(filters.language, i18n.locale, variants)}</option
						>
					{/if}
				</select>
			</label>
			<label class="grid gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('subtitles.sort')}</span>
				<select
					class={[input, 'h-10']}
					value={filters.sort}
					onchange={(event) => change({ sort: event.currentTarget.value as GapFilters['sort'] })}
				>
					{#each gapSorts as sort (sort)}
						<option value={sort}>{t(sortLabels[sort])}</option>
					{/each}
				</select>
			</label>
		</div>

		{#if error && !items}
			<EmptyState icon={SearchX} text={t('subtitles.error')}>
				<button type="button" class={button.secondary} onclick={() => load(filters)}
					>{t('common.retry')}</button
				>
			</EmptyState>
		{:else if items === null}
			<p class="text-sm text-fg-muted">{t('common.loading')}</p>
		{:else if items.length === 0 && isGapFiltered(filters)}
			<EmptyState
				icon={SearchX}
				title={t('subtitles.filtered.title')}
				text={t('subtitles.filtered.text')}
			>
				<button
					type="button"
					class={button.secondary}
					onclick={() => change({ ...noGapFilters, sort: filters.sort })}
					>{t('subtitles.reset')}</button
				>
			</EmptyState>
		{:else if items.length === 0 && !noBazarr}
			<EmptyState
				icon={CircleCheck}
				title={t('subtitles.none.title')}
				text={t('subtitles.none.text')}
			/>
		{:else if items.length > 0}
			<RowList framed label={t('subtitles.title')}>
				{#each items as gap (gap.id)}
					<GapRow {gap} bazarr={found?.bazarr ?? null} onchange={() => (orders += 1)} />
				{/each}
			</RowList>

			{#if found && items.length < found.total}
				<div class="flex justify-center">
					<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
						{loadingMore ? t('common.loading') : t('subtitles.more')}
					</button>
				</div>
			{/if}
		{/if}
	</div>

	{#if found?.bazarr}
		<BazarrPanel version={orders} />
	{/if}
</div>
