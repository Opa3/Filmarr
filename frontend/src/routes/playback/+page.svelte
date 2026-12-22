<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import { listPeople, listPlaybacks, type Person, type Playback } from '#lib/api/playback.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import {
		filterSearch,
		isFiltered,
		noFilters,
		readFilters,
		spans,
		toQuery,
		type PlaybackFilters
	} from '#lib/playback/filters.ts';
	import NowBlock from '#lib/playback/NowBlock.svelte';
	import People from '#lib/playback/People.svelte';
	import PlaybackRow from '#lib/playback/PlaybackRow.svelte';
	import PlaybackTabs from '#lib/playback/PlaybackTabs.svelte';
	import { afterNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { MonitorPlay, SearchX, X } from '@lucide/svelte';

	/**
	 * Who watches what in Jellyfin, and when (FP-25): what runs now, the people, and the history
	 * with filters that stay in the address.
	 */
	const PAGE_SIZE = 50;
	/** The sources whose runs bring new playbacks. */
	const SOURCES = ['playback.sessions', 'playback.activity', 'playback.states'];

	const initial = readFilters(page.url.searchParams);
	let filters = $state<PlaybackFilters>(initial);
	/** What the search field shows; the address follows after a short pause. */
	let typed = $state(initial.q);

	let items = $state<Playback[] | null>(null);
	let total = $state(0);
	let people = $state<Person[]>([]);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Only the newest answer counts when filters change quickly. */
	let asked = 0;

	function change(next: Partial<PlaybackFilters>): void {
		filters = { ...filters, ...next };
		// Only the address changes, so the way back and a reload show the same list.
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/playback')}${filterSearch(filters)}`, { replace: true, shallow: true });
	}

	// A link to this page with other filters (a name in the list, the tab "Verlauf", the entry in
	// the sidebar) changes only the address: the page stays, so its filters follow the address
	// here. What the page pushes itself with `change` is a shallow `goto` and already shown.
	afterNavigate((navigation) => {
		if (navigation.type === 'enter' || navigation.type === 'goto') return;
		const next = readFilters((page.shallow?.url ?? page.url).searchParams);
		filters = next;
		typed = next.q;
	});

	async function load(current: PlaybackFilters): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listPlaybacks(toQuery(current, PAGE_SIZE));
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
			const found = await listPlaybacks(toQuery(filters, PAGE_SIZE, items.length));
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

	async function loadPeople(): Promise<void> {
		try {
			people = await listPeople();
		} catch {
			// The list works without them.
		}
	}

	$effect(() => {
		void load(filters);
	});

	// New playbacks come in by themselves, as long as nobody has loaded more of the list.
	$effect(() => {
		void loadPeople();
		return reloadOnLive(
			() => {
				void loadPeople();
				if (items === null || items.length <= PAGE_SIZE) void load(filters);
			},
			{ sources: SOURCES }
		);
	});

	// The search waits until typing pauses, then goes into the address.
	$effect(() => {
		const text = typed;
		if (text.trim() === filters.q.trim()) return;
		const timer = setTimeout(() => change({ q: text }), 300);
		return () => clearTimeout(timer);
	});

	function reset(): void {
		typed = '';
		change(noFilters);
	}

	const spanLabels = {
		all: 'playback.span.all',
		'1': 'playback.span.1',
		'7': 'playback.span.7',
		'30': 'playback.span.30',
		'90': 'playback.span.90',
		'365': 'playback.span.365'
	} as const;

	/** The film or series the list is narrowed to, by the name its playbacks carry. */
	const titleName = $derived(
		filters.title === null
			? null
			: (items?.find((item) => item.title?.id === filters.title)?.title?.name ??
					`#${filters.title}`)
	);
</script>

<PageHeader title={t('playback.title')} note={items ? t('playback.count', { total }) : undefined} />

<div class="grid grid-cols-[minmax(0,1fr)] gap-6">
	<PlaybackTabs />

	<NowBlock withLink={false} />

	{#if people.length > 0}
		<section class="grid min-w-0 gap-3" aria-labelledby="playback-people">
			<h2 id="playback-people" class="font-semibold">{t('playback.people.title')}</h2>
			<People {people} selected={filters.user} onselect={(user) => change({ user })} />
		</section>
	{/if}

	<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
		<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
			<label class="grid min-w-0 flex-[1_1_14rem] gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('playback.search')}</span>
				<input
					type="search"
					class={[input, 'h-10']}
					bind:value={typed}
					placeholder={t('playback.search.placeholder')}
					autocomplete="off"
				/>
			</label>
			<label class="grid gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('playback.person')}</span>
				<select
					class={[input, 'h-10']}
					value={filters.user}
					onchange={(event) => change({ user: event.currentTarget.value })}
				>
					<option value="">{t('playback.person.all')}</option>
					{#each people as person (person.user_id)}
						<option value={person.user_id}>{person.name}</option>
					{/each}
				</select>
			</label>
			<div class="w-64 max-w-full">
				<Segmented
					label={t('playback.kind')}
					value={filters.kind}
					options={[
						{ value: 'all', label: t('playback.kind.all') },
						{ value: 'movie', label: t('playback.kind.movie') },
						{ value: 'episode', label: t('playback.kind.episode') }
					]}
					onchange={(kind) => change({ kind })}
				/>
			</div>
			<label class="grid gap-1.5">
				<span class="text-xs font-semibold text-fg-muted">{t('playback.span')}</span>
				<select
					class={[input, 'h-10']}
					value={filters.span}
					onchange={(event) =>
						change({ span: event.currentTarget.value as PlaybackFilters['span'] })}
				>
					{#each spans as span (span)}
						<option value={span}>{t(spanLabels[span])}</option>
					{/each}
				</select>
			</label>
			{#if titleName}
				<button
					type="button"
					class={[button.secondary, 'inline-flex h-10 items-center gap-1.5']}
					onclick={() => change({ title: null })}
				>
					<span class="max-w-48 truncate">{titleName}</span>
					<X class="size-4" aria-hidden="true" />
				</button>
			{/if}
		</div>

		{#if error && !items}
			<EmptyState icon={SearchX} text={t('playback.error')}>
				<button type="button" class={button.secondary} onclick={() => load(filters)}
					>{t('common.retry')}</button
				>
			</EmptyState>
		{:else if items === null}
			<p class="text-sm text-fg-muted">{t('common.loading')}</p>
		{:else if items.length === 0 && isFiltered(filters)}
			<EmptyState icon={SearchX} title={t('playback.none.title')} text={t('playback.none.text')}>
				<button type="button" class={button.secondary} onclick={reset}>{t('playback.reset')}</button
				>
			</EmptyState>
		{:else if items.length === 0}
			<EmptyState
				icon={MonitorPlay}
				title={t('playback.empty.title')}
				text={t('playback.empty.text')}
			>
				<a href={resolve('/settings/playback')} class={button.secondary}
					>{t('playback.empty.settings')}</a
				>
			</EmptyState>
		{:else}
			<RowList framed label={t('playback.title')}>
				{#each items as playback (playback.id)}
					<PlaybackRow {playback} showPerson={filters.user === ''} />
				{/each}
			</RowList>

			{#if items.length < total}
				<div class="flex justify-center">
					<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
						{loadingMore ? t('common.loading') : t('playback.more', { shown: items.length, total })}
					</button>
				</div>
			{/if}
		{/if}
	</div>
</div>
