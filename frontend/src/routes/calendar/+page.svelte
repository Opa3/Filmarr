<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { getCalendar, type Calendar } from '#lib/api/calendar.ts';
	import {
		byDay,
		dayKey,
		filterSearch,
		gridRange,
		monthGrid,
		monthOf,
		monthTitle,
		readFilters,
		shiftMonth,
		type CalendarFilters
	} from '#lib/calendar/calendar.ts';
	import DayList from '#lib/calendar/DayList.svelte';
	import MonthGrid from '#lib/calendar/MonthGrid.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button } from '#lib/components/classes.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { queueSources, reloadOnLive, titleEvents } from '#lib/live/live.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { CalendarDays, CalendarX, ChevronLeft, ChevronRight } from '@lucide/svelte';
	import { tick } from 'svelte';

	let filters = $state<CalendarFilters>(readFilters(addressParams()));
	let calendar = $state<Calendar | null>(null);
	/** Month and kind the shown calendar belongs to, so another month does not show the old one. */
	let shownMonth = $state<string | null>(null);
	let failed = $state(false);
	/** Only the newest answer counts when months change quickly. */
	let asked = 0;

	function change(next: Partial<CalendarFilters>): void {
		filters = { ...filters, ...next };
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/calendar')}${filterSearch(filters)}`, {
			replace: true,
			shallow: true
		});
	}

	async function load(month: string, kind: CalendarFilters['kind']): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await getCalendar({
				...gridRange(month),
				kind: kind === 'all' ? undefined : kind
			});
			if (ticket !== asked) return;
			calendar = found;
			shownMonth = `${month}/${kind}`;
			failed = false;
		} catch {
			if (ticket !== asked) return;
			failed = true;
		}
	}

	$effect(() => {
		const { month, kind } = filters;
		void load(month, kind);
		// Where an entry stands moves with the downloads and with every arrival.
		return reloadOnLive(() => void load(month, kind), {
			events: titleEvents,
			sources: queueSources
		});
	});

	/** Opens the list at a day (from "+3 more" in the grid). */
	async function openDay(day: string): Promise<void> {
		change({ view: 'list' });
		await tick();
		document.getElementById(`day-${day}`)?.scrollIntoView({ block: 'start' });
	}

	const today = $derived(dayKey(new Date()));
	const weeks = $derived(monthGrid(filters.month));
	const current = $derived(shownMonth === `${filters.month}/${filters.kind}` ? calendar : null);
	const days = $derived(byDay(current?.entries ?? []));
	/** The days of the month itself that have entries, for the list. */
	const listed = $derived(
		[...days.entries()].filter(([day]) => day.startsWith(`${filters.month}-`))
	);
	const connected = $derived(current?.services.some((service) => service.connected) ?? true);
	const failures = $derived(
		(current?.services ?? []).filter((service) => service.connected && service.error)
	);
	const title = $derived(monthTitle(filters.month, i18n.locale));
	const thisMonth = $derived(filters.month === monthOf(new Date()));
</script>

<PageHeader title={t('calendar.title')} note={t('calendar.note')} />

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
		<div class="grid gap-1.5">
			<span class="text-xs font-semibold text-fg-muted">{t('calendar.month')}</span>
			<div class="flex items-center gap-1">
				<button
					type="button"
					class={[button.secondary, 'grid h-10 w-10 place-content-center px-0']}
					aria-label={t('calendar.previous')}
					title={t('calendar.previous')}
					onclick={() => change({ month: shiftMonth(filters.month, -1) })}
				>
					<ChevronLeft class="size-4" aria-hidden="true" />
				</button>
				<span
					class="min-w-40 px-2 text-center font-title text-lg leading-10 whitespace-nowrap"
					aria-live="polite">{title}</span
				>
				<button
					type="button"
					class={[button.secondary, 'grid h-10 w-10 place-content-center px-0']}
					aria-label={t('calendar.next')}
					title={t('calendar.next')}
					onclick={() => change({ month: shiftMonth(filters.month, 1) })}
				>
					<ChevronRight class="size-4" aria-hidden="true" />
				</button>
				<button
					type="button"
					class={[button.quiet, 'h-10']}
					disabled={thisMonth}
					onclick={() => change({ month: monthOf(new Date()) })}
				>
					{t('calendar.today')}
				</button>
			</div>
		</div>
		<div class="w-64 max-w-full">
			<Segmented
				label={t('calendar.kind')}
				value={filters.kind}
				options={[
					{ value: 'all', label: t('calendar.kind.all') },
					{ value: 'movie', label: t('calendar.kind.movie') },
					{ value: 'series', label: t('calendar.kind.series') }
				]}
				onchange={(kind) => change({ kind })}
			/>
		</div>
		<div class="w-44 max-w-full">
			<Segmented
				label={t('calendar.view')}
				value={filters.view}
				options={[
					{ value: 'month', label: t('calendar.view.month') },
					{ value: 'list', label: t('calendar.view.list') }
				]}
				onchange={(view) => change({ view })}
			/>
		</div>
	</div>

	{#each failures as service (service.kind)}
		<p class="text-sm text-warn" role="status">
			{t('calendar.failed', {
				service: service.kind === 'radarr' ? 'Radarr' : 'Sonarr',
				error: service.error ?? ''
			})}
		</p>
	{/each}

	{#if failed && !current}
		<EmptyState icon={CalendarX} text={t('calendar.error')}>
			<button
				type="button"
				class={button.secondary}
				onclick={() => load(filters.month, filters.kind)}>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if !current}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if !connected}
		<EmptyState
			icon={CalendarDays}
			title={t('calendar.noManagers.title')}
			text={t('calendar.noManagers.text')}
		>
			<a href={resolve('/settings/connections')} class={button.primary}
				>{t('calendar.noManagers.action')}</a
			>
		</EmptyState>
	{:else}
		{#if filters.view === 'month'}
			<div class="max-sm:hidden">
				<MonthGrid {weeks} {days} onmore={openDay} />
			</div>
		{/if}
		<!-- On a phone the month is a list: seven columns do not fit. -->
		<div class={filters.view === 'month' ? 'sm:hidden' : ''}>
			{#if listed.length === 0}
				<EmptyState
					icon={CalendarDays}
					title={t('calendar.empty.title')}
					text={t('calendar.empty.text', { month: title })}
				/>
			{:else}
				<DayList days={listed} {today} />
			{/if}
		</div>
	{/if}
</div>
