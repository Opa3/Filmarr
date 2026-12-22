<script lang="ts">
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
	 * Delete the title from Radarr or Sonarr, with or without its files. Three steps: choose about
	 * the files, read what Radarr or Sonarr hold now (the plan from the backend), then delete with
	 * a second click. Nothing goes before that second click.
	 */
	let {
		titleId,
		service,
		ondeleted
	}: {
		titleId: number;
		/** "Radarr" or "Sonarr". */
		service: string;
		ondeleted: () => void;
	} = $props();

	let step = $state<'closed' | 'choose' | 'confirm' | 'done'>('closed');
	let files = $state(false);
	let plan = $state<DeletionPlan | null>(null);
	let busy = $state(false);
	let problem = $state<MessageKey | null>(null);
	const group = $props.id();

	const problems: Record<DeletionCode, MessageKey> = {
		unknown_title: 'titles.delete.gone',
		not_managed: 'titles.delete.gone',
		unknown_season: 'titles.delete.gone',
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
			if (code === 'confirm' || code === 'changed') {
				plan = null;
				step = 'choose';
			}
		} finally {
			busy = false;
		}
	}

	function look(): Promise<void> {
		return run(async () => {
			plan = await planDeletion(titleId, files);
			step = 'confirm';
		});
	}

	function remove(): Promise<void> {
		return run(async () => {
			if (!plan) return;
			await deleteTitle(plan);
			plan = null;
			step = 'done';
			ondeleted();
		});
	}

	function close(): void {
		step = 'closed';
		plan = null;
		problem = null;
	}

	/** The sentence that says what goes. */
	function what(plan: DeletionPlan): string {
		const name = plan.year ? `${plan.name} (${plan.year})` : plan.name;
		const size = formatBytes(plan.size_bytes, i18n.locale);
		const count =
			plan.kind === 'series'
				? t('titles.delete.episodes', { count: plan.file_count })
				: t('titles.delete.movieFile');
		const params = { service, name, path: plan.path ?? '–', count, size };
		if (plan.file_count === 0) {
			return t(plan.files ? 'titles.delete.planEmptyFiles' : 'titles.delete.planEmpty', params);
		}
		return t(plan.files ? 'titles.delete.planFiles' : 'titles.delete.planKeep', params);
	}
</script>

<div class="grid justify-items-start gap-2 border-t border-border pt-3">
	{#if step === 'closed'}
		<button
			type="button"
			class={[button.smallWarn, 'inline-flex items-center gap-1']}
			onclick={() => {
				files = false;
				step = 'choose';
			}}
			><Trash2 class="size-3.5" aria-hidden="true" />{t('titles.delete.open', { service })}</button
		>
	{:else if step === 'choose'}
		<fieldset class="grid gap-2 text-sm">
			<legend class="mb-1 font-semibold">{t('titles.delete.question', { service })}</legend>
			<label class="flex items-start gap-2">
				<input type="radio" name={group} value={false} bind:group={files} class="mt-1" />
				<span>{t('titles.delete.keepFiles', { service })}</span>
			</label>
			<label class="flex items-start gap-2">
				<input type="radio" name={group} value={true} bind:group={files} class="mt-1" />
				<span>{t('titles.delete.withFiles')}</span>
			</label>
		</fieldset>
		<span class="flex flex-wrap gap-2">
			<button type="button" class={button.smallSecondary} disabled={busy} onclick={look}
				>{t('titles.delete.look')}</button
			>
			<button type="button" class={button.smallQuiet} disabled={busy} onclick={close}
				>{t('titles.delete.cancel')}</button
			>
		</span>
	{:else if step === 'confirm' && plan}
		<p class="text-sm" role="status">{what(plan)}</p>
		{#if plan.files && plan.file_count > 0}
			<p class="text-sm text-danger">{t('titles.delete.final', { service })}</p>
		{/if}
		<span class="flex flex-wrap gap-2">
			<button type="button" class={button.smallDanger} disabled={busy} onclick={remove}
				>{plan.files ? t('titles.delete.nowFiles') : t('titles.delete.now', { service })}</button
			>
			<button type="button" class={button.smallQuiet} disabled={busy} onclick={close}
				>{t('titles.delete.cancel')}</button
			>
		</span>
	{:else if step === 'done'}
		<p class="text-sm text-fg-muted" role="status">{t('titles.delete.done', { service })}</p>
	{/if}
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem, { service })}</p>
	{/if}
</div>
