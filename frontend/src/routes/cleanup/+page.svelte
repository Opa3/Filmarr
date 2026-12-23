<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import {
		cleanupRules,
		listSuggestions,
		type CleanupChecked,
		type CleanupRules,
		type Suggestion
	} from '#lib/api/cleanup.ts';
	import SuggestionRow from '#lib/cleanup/SuggestionRow.svelte';
	import {
		cleanupFilterSearch,
		noCleanupFilters,
		readCleanup,
		toSuggestionQuery,
		type CleanupFilters
	} from '#lib/cleanup/filters.ts';
	import { nothing, rulesSentence } from '#lib/cleanup/words.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { formatBytes, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { noUnwatchedFilters, twoMonths, unwatchedFilterSearch } from '#lib/playback/unwatched.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { Archive, BrushCleaning, SearchX } from '@lucide/svelte';

	/**
	 * "Aufräumen" (FP-21.1): what could go to free room, the biggest first, each with its reason.
	 * Every suggestion is passed over or deleted one by one; deleting goes through the
	 * confirmation of FP-14. The filters stay in the address.
	 */
	const PAGE_SIZE = 50;
	/** Runs that bring new playbacks, or new files and sizes. */
	const SOURCES = ['playback.activity', 'playback.states', 'radarr.titles', 'sonarr.titles'];

	let filters = $state<CleanupFilters>(readCleanup(addressParams()));
	let items = $state<Suggestion[] | null>(null);
	let total = $state(0);
	let totalSize = $state(0);
	let passed = $state(0);
	let rules = $state<CleanupRules | null>(null);
	let checked = $state<CleanupChecked | null>(null);
	let paused = $state<'off' | 'stale' | null>(null);
	let readAt = $state<string | null>(null);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Only the newest answer counts when filters change quickly. */
	let asked = 0;

	function change(next: Partial<CleanupFilters>): void {
		filters = { ...filters, ...next };
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/cleanup')}${cleanupFilterSearch(filters)}`, {
			replace: true,
			shallow: true
		});
	}

	async function load(current: CleanupFilters): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listSuggestions(toSuggestionQuery(current, PAGE_SIZE));
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
			totalSize = found.total_size_bytes;
			passed = found.dismissed;
			rules = found.rules;
			checked = found.checked;
			paused = found.paused;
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
			const found = await listSuggestions(toSuggestionQuery(filters, PAGE_SIZE, items.length));
			if (ticket !== asked) return;
			items = [...items, ...found.items];
			total = found.total;
			totalSize = found.total_size_bytes;
			passed = found.dismissed;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingMore = false;
		}
	}

	$effect(() => {
		void load(filters);
	});

	// New playbacks and files change the suggestions, as long as nobody has loaded more.
	$effect(() =>
		reloadOnLive(
			() => {
				if (items === null || items.length <= PAGE_SIZE) void load(filters);
			},
			{ sources: SOURCES }
		)
	);

	function key(item: Suggestion): string {
		return `${item.title.id}:${item.season_number ?? ''}`;
	}

	const empty = $derived(checked && rules ? nothing(checked, rules, filters.kind) : null);
	const ruleText = $derived(rules ? rulesSentence(rules, i18n.locale) : null);
	const pausedText = $derived(
		paused === 'off'
			? t('cleanup.paused.off')
			: readAt
				? t('cleanup.paused.stale', { time: formatRelative(readAt, i18n.locale) })
				: t('cleanup.paused.never')
	);
	const unwatched = `${resolve('/playback/unwatched')}${unwatchedFilterSearch({ ...noUnwatchedFilters, idle: twoMonths })}`;
</script>

<PageHeader
	title={t('cleanup.title')}
	note={items && !filters.passed && total > 0
		? t('cleanup.note', { total, size: formatBytes(totalSize, i18n.locale) })
		: undefined}
>
	{#snippet actions()}
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query -->
		<a href={unwatched} class={button.secondary}>{t('cleanup.unwatched')}</a>
	{/snippet}
</PageHeader>

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	<div class="grid gap-1 text-sm text-fg-muted">
		<p>{t('cleanup.hint')}</p>
		{#if ruleText}
			<p>
				{t(ruleText.key, ruleText.params)}
				<a href={resolve('/settings/cleanup')} class="text-fg underline hover:no-underline"
					>{t('cleanup.rules.change')}</a
				>
			</p>
		{/if}
		{#if checked && checked.unknown > 0 && !filters.passed}
			<p>{t('cleanup.unknown', { count: checked.unknown })}</p>
		{/if}
	</div>

	{#if paused}
		<EmptyState icon={BrushCleaning} title={t('cleanup.paused.title')} text={pausedText}>
			<a href={resolve('/settings/playback')} class={button.secondary}
				>{t('cleanup.paused.settings')}</a
			>
		</EmptyState>
	{/if}

	<div class={['flex flex-wrap items-end gap-x-4 gap-y-3', paused && 'hidden']}>
		<div class="w-64 max-w-full">
			<Segmented
				label={t('cleanup.view')}
				value={filters.passed ? 'passed' : 'open'}
				options={[
					{ value: 'open', label: t('cleanup.view.open') },
					{ value: 'passed', label: t('cleanup.view.passed', { count: passed }) }
				]}
				onchange={(view) => change({ passed: view === 'passed' })}
			/>
		</div>
		<div class="w-64 max-w-full">
			<Segmented
				label={t('cleanup.kind')}
				value={filters.kind}
				options={[
					{ value: 'all', label: t('cleanup.kind.all') },
					{ value: 'movie', label: t('cleanup.kind.movie') },
					{ value: 'series', label: t('cleanup.kind.series') }
				]}
				onchange={(kind) => change({ kind })}
			/>
		</div>
		<label class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('cleanup.rule')}</span>
			<select
				class={[input, 'h-10']}
				value={filters.rule}
				onchange={(event) => change({ rule: event.currentTarget.value as CleanupFilters['rule'] })}
			>
				<option value="all">{t('cleanup.rule.all')}</option>
				{#each cleanupRules as rule (rule)}
					<option value={rule}>{t(`cleanup.rule.${rule}`)}</option>
				{/each}
			</select>
		</label>
	</div>

	{#if paused}
		<!-- nothing to list while the watched states are not current -->
	{:else if error && !items}
		<EmptyState icon={SearchX} text={t('cleanup.error')}>
			<button type="button" class={button.secondary} onclick={() => load(filters)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if items === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if items.length === 0 && filters.passed}
		<EmptyState
			icon={Archive}
			title={t('cleanup.noPassed.title')}
			text={t('cleanup.noPassed.text')}
		/>
	{:else if items.length === 0 && filters.rule !== 'all'}
		<EmptyState icon={SearchX} title={t('cleanup.none.title')} text={t('cleanup.none.text')}>
			<button
				type="button"
				class={button.secondary}
				onclick={() => change({ ...noCleanupFilters, passed: filters.passed })}
				>{t('cleanup.reset')}</button
			>
		</EmptyState>
	{:else if items.length === 0 && empty}
		<EmptyState
			icon={BrushCleaning}
			title={t(empty.title)}
			text={empty.sentences.map((sentence) => t(sentence.key, sentence.params)).join(' ')}
		/>
	{:else}
		<RowList framed label={t('cleanup.title')}>
			{#each items as item (key(item))}
				<SuggestionRow {item} onchange={() => load(filters)} />
			{/each}
		</RowList>

		{#if items.length < total}
			<div class="flex justify-center">
				<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
					{loadingMore ? t('common.loading') : t('cleanup.more', { shown: items.length, total })}
				</button>
			</div>
		{/if}
	{/if}
</div>
