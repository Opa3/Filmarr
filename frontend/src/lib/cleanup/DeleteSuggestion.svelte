<script lang="ts">
	import type { Suggestion } from '#lib/api/cleanup.ts';
	import {
		deleteTitle,
		deletionCode,
		planDeletion,
		type DeletionCode,
		type DeletionPlan
	} from '#lib/api/deletions.ts';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t, type MessageKey } from '#lib/i18n/index.svelte.ts';
	import { Trash2 } from '@lucide/svelte';

	/**
	 * Delete a suggested film, series or season with its files, through the deletion of FP-14:
	 * first Radarr or Sonarr say what goes now (the plan), then a second click deletes exactly
	 * that. Nothing goes before the second click. A season: Sonarr stops monitoring it and deletes
	 * its episode files; the series stays.
	 */
	let { item, ondeleted }: { item: Suggestion; ondeleted: () => void } = $props();

	const service = $derived(item.title.kind === 'movie' ? 'Radarr' : 'Sonarr');

	let plan = $state<DeletionPlan | null>(null);
	let done = $state(false);
	let busy = $state(false);
	let problem = $state<MessageKey | null>(null);

	const problems: Record<DeletionCode, MessageKey> = {
		unknown_title: 'titles.delete.gone',
		not_managed: 'titles.delete.gone',
		unknown_season: 'cleanup.delete.seasonGone',
		gone: 'titles.delete.gone',
		no_connection: 'titles.delete.noConnection',
		confirm: 'titles.delete.expired',
		changed: 'titles.delete.changed',
		refused: 'titles.delete.refused',
		auth: 'titles.delete.auth',
		unreachable: 'titles.delete.unreachable'
	};

	async function run(action: () => Promise<void>): Promise<void> {
		busy = true;
		problem = null;
		try {
			await action();
		} catch (error) {
			const code = deletionCode(error);
			problem = code ? problems[code] : 'titles.delete.failed';
			// An old code or a changed title: the plan has to be read again.
			plan = null;
		} finally {
			busy = false;
		}
	}

	function look(): Promise<void> {
		return run(async () => {
			const seasons = item.season_number === null ? [] : [item.season_number];
			plan = await planDeletion(item.title.id, true, seasons);
		});
	}

	function remove(): Promise<void> {
		return run(async () => {
			if (!plan) return;
			await deleteTitle(plan);
			plan = null;
			done = true;
			ondeleted();
		});
	}

	/** The sentence that says what goes, as on the title page. */
	function what(plan: DeletionPlan): string {
		const name = plan.year ? `${plan.name} (${plan.year})` : plan.name;
		const size = formatBytes(plan.size_bytes, i18n.locale);
		const count =
			plan.kind === 'series'
				? t('titles.delete.episodes', { count: plan.file_count })
				: t('titles.delete.movieFile');
		const params = { service, name, path: plan.path ?? '–', count, size };
		if (plan.seasons.length > 0) {
			return t('cleanup.delete.planSeason', { ...params, season: plan.seasons.join(', ') });
		}
		return t(
			plan.file_count === 0 ? 'titles.delete.planEmptyFiles' : 'titles.delete.planFiles',
			params
		);
	}
</script>

{#if done}
	<p class="basis-full text-sm text-fg-muted" role="status">{t('cleanup.delete.done')}</p>
{:else if plan}
	<div class="grid basis-full justify-items-start gap-2 border-t border-border pt-2">
		<p class="text-sm" role="status">{what(plan)}</p>
		{#if plan.file_count > 0}
			<p class="text-sm text-danger">{t('titles.delete.final', { service })}</p>
		{/if}
		<span class="flex flex-wrap gap-2">
			<button type="button" class={button.smallDanger} disabled={busy} onclick={remove}
				>{t('titles.delete.nowFiles')}</button
			>
			<button type="button" class={button.smallQuiet} disabled={busy} onclick={() => (plan = null)}
				>{t('titles.delete.cancel')}</button
			>
		</span>
	</div>
{:else}
	<button
		type="button"
		class={[button.smallWarn, 'inline-flex items-center gap-1']}
		disabled={busy}
		onclick={look}><Trash2 class="size-3.5" aria-hidden="true" />{t('cleanup.delete.open')}</button
	>
{/if}
{#if problem}
	<p class="basis-full text-sm text-danger" role="alert">{t(problem, { service })}</p>
{/if}
