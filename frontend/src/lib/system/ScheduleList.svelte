<script lang="ts">
	import { problemOf } from '#lib/api/problems.ts';
	import {
		listSchedules,
		runSchedule,
		setScheduleEnabled,
		type Schedule
	} from '#lib/api/system.ts';
	import { button } from '#lib/components/classes.ts';
	import DataTable from '#lib/components/DataTable.svelte';
	import { durationParts, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { scheduleName } from './labels.ts';

	/**
	 * The recurring jobs: how often each runs, when it last ran and runs next, a switch to stop
	 * it and a button to run it now. `version` rises when the list should load again.
	 */
	let { version = 0, onrun }: { version?: number; onrun?: () => void } = $props();

	let schedules = $state<Schedule[] | null>(null);
	let problem = $state<string | null>(null);
	let busy = $state<string | null>(null);

	async function load(): Promise<void> {
		try {
			schedules = await listSchedules();
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		void version;
		void load();
	});

	async function act(schedule: Schedule, action: () => Promise<unknown>): Promise<void> {
		busy = schedule.name;
		try {
			await action();
			problem = null;
			onrun?.();
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			busy = null;
			await load();
		}
	}

	function every(seconds: number): string {
		return durationParts(seconds)
			.map((part) => t(part.key, { count: part.count }))
			.join(' ');
	}
</script>

<div class="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
	<h3 class="font-semibold">{t('system.schedules')}</h3>
	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{/if}
	{#if schedules === null && !problem}
		<p class="text-fg-muted">{t('common.loading')}</p>
	{:else if schedules && schedules.length === 0}
		<p class="rounded-lg border border-dashed border-border px-4 py-6 text-center text-fg-muted">
			{t('system.schedules.empty')}
		</p>
	{:else if schedules}
		<DataTable label={t('system.schedules')}>
			{#snippet head()}
				<th>{t('system.schedule.name')}</th>
				<th>{t('system.schedule.every')}</th>
				<th>{t('system.schedule.last')}</th>
				<th>{t('system.schedule.next')}</th>
				<th>{t('system.schedule.enabled')}</th>
				<th aria-label={t('system.schedule.actions')}></th>
			{/snippet}
			{#each schedules as schedule (schedule.name)}
				{@const name = scheduleName(schedule)}
				<tr>
					<td>
						{name}
						{#if schedule.active}
							<span class="ml-1 text-info">· {t('system.schedule.active')}</span>
						{/if}
					</td>
					<td class="whitespace-nowrap">{every(schedule.interval_seconds)}</td>
					<td class="whitespace-nowrap text-fg-muted">
						{#if schedule.last_run_at}
							<time
								datetime={schedule.last_run_at}
								title={formatDateTime(schedule.last_run_at, i18n.locale)}
							>
								{formatRelative(schedule.last_run_at, i18n.locale)}
							</time>
						{:else}
							{t('system.schedule.never')}
						{/if}
					</td>
					<td class="whitespace-nowrap text-fg-muted">
						{#if !schedule.enabled}
							{t('system.schedule.off')}
						{:else if schedule.next_run_at}
							<time
								datetime={schedule.next_run_at}
								title={formatDateTime(schedule.next_run_at, i18n.locale)}
							>
								{formatRelative(schedule.next_run_at, i18n.locale)}
							</time>
						{/if}
					</td>
					<td>
						<input
							type="checkbox"
							checked={schedule.enabled}
							disabled={busy === schedule.name}
							aria-label={t('system.schedule.enabledFor', { name })}
							onchange={(event) =>
								act(schedule, () => setScheduleEnabled(schedule.name, event.currentTarget.checked))}
						/>
					</td>
					<td class="text-right">
						<button
							type="button"
							disabled={busy === schedule.name || schedule.active}
							onclick={() => act(schedule, () => runSchedule(schedule.name))}
							class={button.smallSecondary}
						>
							{t('system.schedule.runNow')}
						</button>
					</td>
				</tr>
			{/each}
		</DataTable>
	{/if}
</div>
