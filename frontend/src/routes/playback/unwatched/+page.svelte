<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import { listPeople, type Person } from '#lib/api/playback.ts';
	import { listRequesters, listUnwatched, type UnwatchedEntry } from '#lib/api/unwatched.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import OutdatedHint from '#lib/playback/OutdatedHint.svelte';
	import PlaybackTabs from '#lib/playback/PlaybackTabs.svelte';
	import SpanField from '#lib/playback/SpanField.svelte';
	import UnwatchedRow from '#lib/playback/UnwatchedRow.svelte';
	import {
		isUnwatchedFiltered,
		noUnwatchedFilters,
		readUnwatched,
		toUnwatchedQuery,
		unwatchedFilterSearch,
		unwatchedSorts,
		type UnwatchedFilters
	} from '#lib/playback/unwatched.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { HardDrive, SearchX } from '@lucide/svelte';

	/**
	 * "Nicht mehr angeschaut" (FP-25): films, series and seasons nobody (or one person) has
	 * watched for a while, with the room they take, for the cleanup. Every filter stays in the
	 * address; nothing is deleted here.
	 */
	const PAGE_SIZE = 50;
	/** Runs that bring new playbacks, or new files and sizes. */
	const SOURCES = ['playback.activity', 'playback.states', 'radarr.titles', 'sonarr.titles'];

	let filters = $state<UnwatchedFilters>(readUnwatched(addressParams()));
	let items = $state<UnwatchedEntry[] | null>(null);
	let total = $state(0);
	let totalSize = $state(0);
	let outdated = $state<'off' | 'stale' | null>(null);
	let readAt = $state<string | null>(null);
	let people = $state<Person[]>([]);
	let requesters = $state<string[]>([]);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Only the newest answer counts when filters change quickly. */
	let asked = 0;

	function change(next: Partial<UnwatchedFilters>): void {
		filters = { ...filters, ...next };
		// Only the address changes, so the way back and a reload show the same list.
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/playback/unwatched')}${unwatchedFilterSearch(filters)}`, {
			replace: true,
			shallow: true
		});
	}

	async function load(current: UnwatchedFilters): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listUnwatched(toUnwatchedQuery(current, PAGE_SIZE));
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
			totalSize = found.total_size_bytes;
			outdated = found.outdated;
			readAt = found.watched_read_at;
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
			const found = await listUnwatched(toUnwatchedQuery(filters, PAGE_SIZE, items.length));
			if (ticket !== asked) return;
			items = [...items, ...found.items];
			total = found.total;
			totalSize = found.total_size_bytes;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingMore = false;
		}
	}

	async function loadChoices(): Promise<void> {
		const [foundPeople, foundRequesters] = await Promise.allSettled([
			listPeople(),
			listRequesters()
		]);
		// The list works without them.
		if (foundPeople.status === 'fulfilled') people = foundPeople.value;
		if (foundRequesters.status === 'fulfilled') requesters = foundRequesters.value;
	}

	$effect(() => {
		void load(filters);
	});

	// New playbacks and files change the list, as long as nobody has loaded more of it.
	$effect(() => {
		void loadChoices();
		return reloadOnLive(
			() => {
				if (items === null || items.length <= PAGE_SIZE) void load(filters);
			},
			{ sources: SOURCES }
		);
	});

	function key(entry: UnwatchedEntry): string {
		return `${entry.title.id}:${entry.season_number ?? ''}`;
	}

	const sortLabels = {
		size: 'unwatched.sort.size',
		watched: 'unwatched.sort.watched',
		added: 'unwatched.sort.added'
	} as const;

	/** A person or requester from the address that the lists do not know (yet). */
	const unknownPerson = $derived(
		filters.by !== '' && !people.some((person) => person.user_id === filters.by)
	);
	const unknownRequester = $derived(
		filters.requested !== '' && !requesters.includes(filters.requested)
	);
</script>

<PageHeader
	title={t('playback.title')}
	note={items
		? t('unwatched.note', { total, size: formatBytes(totalSize, i18n.locale) })
		: undefined}
/>

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	<PlaybackTabs />

	<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
		<SpanField
			label={t('unwatched.idle')}
			value={filters.idle}
			onchange={(idle) => change({ idle })}
		/>
		<label class="grid gap-1.5" title={t('unwatched.person.hint')}>
			<span class="text-xs font-semibold text-fg-muted">{t('unwatched.person')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.by}
				onchange={(event) => change({ by: event.currentTarget.value })}
			>
				<option value="">{t('unwatched.person.all')}</option>
				{#each people as person (person.user_id)}
					<option value={person.user_id}>{person.name}</option>
				{/each}
				{#if unknownPerson}<option value={filters.by}>{filters.by}</option>{/if}
			</select>
		</label>
		<div class="w-64 max-w-full">
			<Segmented
				label={t('unwatched.kind')}
				value={filters.kind}
				options={[
					{ value: 'all', label: t('unwatched.kind.all') },
					{ value: 'movie', label: t('unwatched.kind.movie') },
					{ value: 'series', label: t('unwatched.kind.series') }
				]}
				onchange={(kind) => change({ kind })}
			/>
		</div>
		<SpanField
			label={t('unwatched.added')}
			value={filters.added}
			onchange={(added) => change({ added })}
		/>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('unwatched.size')}</span>
			<input
				type="number"
				min="0"
				step="any"
				inputmode="decimal"
				class={[input, 'h-10 w-28']}
				value={filters.size ?? ''}
				placeholder={t('unwatched.span.any')}
				onchange={(event) => {
					const size = Number(event.currentTarget.value);
					change({ size: Number.isFinite(size) && size > 0 ? size : null });
				}}
			/>
		</label>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('unwatched.requested')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.requested}
				onchange={(event) => change({ requested: event.currentTarget.value })}
			>
				<option value="">{t('unwatched.requested.any')}</option>
				{#each requesters as name (name)}
					<option value={name}>{name}</option>
				{/each}
				{#if unknownRequester}<option value={filters.requested}>{filters.requested}</option>{/if}
			</select>
		</label>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('unwatched.sort')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.sort}
				onchange={(event) =>
					change({ sort: event.currentTarget.value as UnwatchedFilters['sort'] })}
			>
				{#each unwatchedSorts as sort (sort)}
					<option value={sort}>{t(sortLabels[sort])}</option>
				{/each}
			</select>
		</label>
		<div class="flex h-10 flex-wrap items-center gap-x-4 gap-y-1 text-sm">
			<label class="flex items-center gap-2">
				<input
					type="checkbox"
					checked={filters.never}
					onchange={(event) => change({ never: event.currentTarget.checked })}
				/>
				{t('unwatched.never')}
			</label>
			<label class="flex items-center gap-2">
				<input
					type="checkbox"
					checked={filters.seasons}
					onchange={(event) => change({ seasons: event.currentTarget.checked })}
				/>
				{t('unwatched.seasons')}
			</label>
		</div>
	</div>

	<p class="text-sm text-fg-muted">{t('unwatched.hint')}</p>
	<OutdatedHint {outdated} {readAt} />

	{#if error && !items}
		<EmptyState icon={SearchX} text={t('unwatched.error')}>
			<button type="button" class={button.secondary} onclick={() => load(filters)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if items === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if items.length === 0 && isUnwatchedFiltered(filters)}
		<EmptyState icon={SearchX} title={t('unwatched.none.title')} text={t('unwatched.none.text')}>
			<button type="button" class={button.secondary} onclick={() => change(noUnwatchedFilters)}
				>{t('unwatched.reset')}</button
			>
		</EmptyState>
	{:else if items.length === 0}
		<EmptyState
			icon={HardDrive}
			title={t('unwatched.empty.title')}
			text={t('unwatched.empty.text')}
		/>
	{:else}
		<RowList framed label={t('playback.tabs.unwatched')}>
			{#each items as entry (key(entry))}
				<UnwatchedRow {entry} />
			{/each}
		</RowList>

		{#if items.length < total}
			<div class="flex justify-center">
				<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
					{loadingMore ? t('common.loading') : t('unwatched.more', { shown: items.length, total })}
				</button>
			</div>
		{/if}
	{/if}
</div>
