<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import { listTitles, type Title } from '#lib/api/titles.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { readStored, writeStored } from '#lib/storage.ts';
	import {
		filterSearch,
		isFiltered,
		noFilters,
		readFilters,
		shows,
		sorts,
		toQuery,
		type TitleFilters
	} from '#lib/titles/filters.ts';
	import TitleCard from '#lib/titles/TitleCard.svelte';
	import TitleRow from '#lib/titles/TitleRow.svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { Film, SearchX } from '@lucide/svelte';

	/** A row of tiles is four to eight wide; 48 fills whole rows at most widths. */
	const PAGE_SIZE = 48;
	const VIEW_KEY = 'filmarr.titles.view';

	type View = 'tiles' | 'list';

	const initial = readFilters(addressParams());
	let filters = $state<TitleFilters>(initial);
	let view = $state<View>(readStored(VIEW_KEY) === 'list' ? 'list' : 'tiles');
	/** What the search field shows; the address follows after a short pause. */
	let typed = $state(initial.q);

	let items = $state<Title[] | null>(null);
	let total = $state(0);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Only the newest answer counts when filters change quickly. */
	let asked = 0;

	function change(next: Partial<TitleFilters>): void {
		filters = { ...filters, ...next };
		// Only the address changes, so the way back and a reload show the same list.
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/titles')}${filterSearch(filters)}`, { replace: true, shallow: true });
	}

	async function load(current: TitleFilters): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listTitles(toQuery(current, PAGE_SIZE));
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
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
			const found = await listTitles(toQuery(filters, PAGE_SIZE, items.length));
			if (ticket !== asked) return;
			const known = new Set(items.map((item) => item.id));
			items = [...items, ...found.items.filter((item) => !known.has(item.id))];
			total = found.total;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingMore = false;
		}
	}

	$effect(() => {
		void load(filters);
	});

	// The search waits until typing pauses, then goes into the address.
	$effect(() => {
		const text = typed;
		if (text.trim() === filters.q.trim()) return;
		const timer = setTimeout(() => change({ q: text }), 300);
		return () => clearTimeout(timer);
	});

	function setView(next: View): void {
		view = next;
		writeStored(VIEW_KEY, next);
	}

	function reset(): void {
		typed = '';
		change(noFilters);
	}

	const showLabels = {
		all: 'titles.show.all',
		waiting: 'titles.show.waiting',
		loading: 'titles.show.loading',
		there: 'titles.show.there',
		problem: 'titles.show.problem',
		idle: 'titles.show.idle',
		removed: 'titles.show.removed'
	} as const;
	const sortLabels = {
		name: 'titles.sort.name',
		added: 'titles.sort.added',
		changed: 'titles.sort.changed',
		year: 'titles.sort.year'
	} as const;
</script>

<PageHeader title={t('titles.title')} note={items ? t('titles.count', { total }) : undefined} />

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
		<label class="grid min-w-0 flex-[1_1_14rem] gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('titles.search')}</span>
			<input
				type="search"
				class={[input, 'h-10']}
				bind:value={typed}
				placeholder={t('titles.search.placeholder')}
				autocomplete="off"
			/>
		</label>
		<div class="w-56 max-w-full">
			<Segmented
				label={t('titles.kind')}
				value={filters.kind}
				options={[
					{ value: 'all', label: t('titles.kind.all') },
					{ value: 'movie', label: t('titles.kind.movies') },
					{ value: 'series', label: t('titles.kind.seriesPlural') }
				]}
				onchange={(kind) => change({ kind })}
			/>
		</div>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('titles.show')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.show}
				onchange={(event) => change({ show: event.currentTarget.value as TitleFilters['show'] })}
			>
				{#each shows as show (show)}
					<option value={show}>{t(showLabels[show])}</option>
				{/each}
			</select>
		</label>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('titles.sort')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.sort}
				onchange={(event) => change({ sort: event.currentTarget.value as TitleFilters['sort'] })}
			>
				{#each sorts as sort (sort)}
					<option value={sort}>{t(sortLabels[sort])}</option>
				{/each}
			</select>
		</label>
		<div class="w-44 max-w-full">
			<Segmented
				label={t('titles.view')}
				value={view}
				options={[
					{ value: 'tiles', label: t('titles.view.tiles') },
					{ value: 'list', label: t('titles.view.list') }
				]}
				onchange={setView}
			/>
		</div>
	</div>

	{#if error && !items}
		<EmptyState icon={SearchX} text={t('titles.error')}>
			<button type="button" class={button.secondary} onclick={() => load(filters)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if items === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if items.length === 0 && isFiltered(filters)}
		<EmptyState icon={SearchX} title={t('titles.none.title')} text={t('titles.none.text')}>
			<button type="button" class={button.secondary} onclick={reset}>{t('titles.reset')}</button>
		</EmptyState>
	{:else if items.length === 0}
		<EmptyState icon={Film} title={t('titles.empty.title')} text={t('titles.empty.text')}>
			<a href={resolve('/settings/connections')} class={button.primary}
				>{t('titles.empty.action')}</a
			>
		</EmptyState>
	{:else}
		{#if view === 'tiles'}
			<ul
				class="grid grid-cols-[repeat(auto-fill,minmax(min(9.5rem,calc(50%-0.5rem)),1fr))] gap-x-4 gap-y-6"
			>
				{#each items as title (title.id)}
					<li class="min-w-0"><TitleCard {title} /></li>
				{/each}
			</ul>
		{:else}
			<RowList framed label={t('titles.title')}>
				{#each items as title (title.id)}
					<TitleRow {title} />
				{/each}
			</RowList>
		{/if}

		{#if items.length < total}
			<div class="flex justify-center">
				<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
					{loadingMore ? t('common.loading') : t('titles.more', { shown: items.length, total })}
				</button>
			</div>
		{/if}
	{/if}
</div>
