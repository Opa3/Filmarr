<script lang="ts">
	import {
		decideMany,
		failureOf,
		type BulkAction,
		type Intervention
	} from '#lib/api/interventions.ts';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { interventionCount } from './count.svelte.ts';
	import {
		REQUEST_SIZE,
		choiceLabel,
		choicesFor,
		chunk,
		failureOfAnswer,
		isUnmatched,
		type Choice
	} from './bulk.ts';
	import { failureText, releaseOf, serviceOf } from './options.ts';
	import { Loader } from '@lucide/svelte';

	/**
	 * What is done with the cards ticked on the page: one answer for all of them. A run asks the
	 * backend ten at a time, so that it can show how far it is and be stopped. Each card goes on
	 * its own: one that cannot be decided is named below, and stays ticked. Taking downloads away
	 * asks again first, with what goes.
	 */
	let {
		selected,
		onclear,
		onfinish
	}: {
		/** The ticked cards. */
		selected: Intervention[];
		onclear: () => void;
		/** A run is over (or stopped): who was decided, who was not. */
		onfinish: (result: { done: number[]; failed: number[] }) => void;
	} = $props();

	const choices = $derived(choicesFor(selected));
	const byId = $derived(new Map(selected.map((item) => [item.id, item])));

	let confirming = $state<Choice | null>(null);
	/** Taking away downloads no title belongs to: the person says they looked. */
	let checked = $state(false);
	let running = $state<{ choice: Choice; total: number; handled: number } | null>(null);
	let stopping = false;
	let report = $state<{
		action: BulkAction;
		done: number;
		notOk: string[];
		failed: { id: number; text: string }[];
	} | null>(null);

	const unmatched = $derived(
		confirming
			? confirming.ids.filter((id) => {
					const item = byId.get(id);
					return item !== undefined && isUnmatched(item);
				}).length
			: 0
	);
	const mustCheck = $derived(unmatched > 0);
	const sample = $derived(
		confirming
			? confirming.ids
					.slice(0, 5)
					.map((id) => byId.get(id))
					.filter((item): item is Intervention => item !== undefined)
			: []
	);

	function nameOf(item: Intervention): string {
		return item.title?.name ?? releaseOf(item) ?? serviceOf(item) ?? `#${item.id}`;
	}

	function pick(choice: Choice): void {
		report = null;
		checked = false;
		if (choice.destructive) {
			confirming = confirming?.action === choice.action ? null : choice;
			return;
		}
		confirming = null;
		void run(choice);
	}

	async function run(choice: Choice): Promise<void> {
		const names = new Map(selected.map((item) => [item.id, nameOf(item)]));
		confirming = null;
		stopping = false;
		running = { choice, total: choice.ids.length, handled: 0 };
		const result = { done: [] as number[], failed: [] as number[] };
		const notOk: string[] = [];
		const failed: { id: number; text: string }[] = [];
		for (const part of chunk(choice.ids, REQUEST_SIZE)) {
			if (stopping) break;
			try {
				const answer = await decideMany({
					ids: part,
					action: choice.action,
					confirm: choice.destructive ? true : undefined
				});
				for (const done of answer.done) {
					result.done.push(done.id);
					if (!done.ok) notOk.push(names.get(done.id) ?? `#${done.id}`);
				}
				for (const one of answer.failed) {
					result.failed.push(one.id);
					const text = failureText(failureOfAnswer(one));
					failed.push({ id: one.id, text: t(text.key, text.params) });
				}
			} catch (error) {
				// The whole request did not go through: these were not decided, and the rest
				// would meet the same wall.
				const text = failureText(failureOf(error));
				for (const id of part) {
					result.failed.push(id);
					failed.push({ id, text: t(text.key, text.params) });
				}
				break;
			} finally {
				if (running) running.handled += part.length;
			}
		}
		const left = choice.ids.filter(
			(id) => !result.done.includes(id) && !result.failed.includes(id)
		);
		report = {
			action: choice.action,
			done: result.done.length,
			notOk,
			failed: failed.map((one) => ({
				id: one.id,
				text: `${names.get(one.id) ?? `#${one.id}`}: ${one.text}`
			}))
		};
		running = null;
		void interventionCount.refresh();
		onfinish({ done: result.done, failed: [...result.failed, ...left] });
	}

	const description = $derived.by(() => {
		if (!confirming) return '';
		const key =
			confirming.action === 'blocklist_search'
				? 'interventions.bulk.confirm.blocklist_search'
				: 'interventions.bulk.confirm.remove';
		return t(key, { count: confirming.ids.length });
	});
</script>

<div
	class="grid gap-3 rounded-lg border border-border bg-surface-raised p-3"
	role="region"
	aria-label={t('interventions.bulk.region')}
>
	<div class="flex flex-wrap items-center gap-2">
		<span class="text-sm font-semibold tabular-nums">
			{t('interventions.bulk.selected', { count: selected.length })}
		</span>
		<button type="button" class={button.quiet} disabled={running !== null} onclick={onclear}>
			{t('interventions.bulk.clear')}
		</button>
		<span class="flex-1"></span>
		{#if running}
			<span class="inline-flex items-center gap-2 text-sm text-fg-muted" role="status">
				<Loader class="size-4 animate-spin" aria-hidden="true" />
				{t('interventions.bulk.running', {
					action: t(choiceLabel(running.choice.action)),
					handled: running.handled,
					total: running.total
				})}
			</span>
			<button type="button" class={button.secondary} onclick={() => (stopping = true)}>
				{t('interventions.bulk.stop')}
			</button>
		{:else}
			{#each choices as choice (choice.action)}
				<button
					type="button"
					class={[
						button.secondary,
						choice.destructive && 'text-danger',
						confirming?.action === choice.action && 'bg-surface-sunken'
					]}
					aria-expanded={choice.destructive ? confirming?.action === choice.action : undefined}
					onclick={() => pick(choice)}
				>
					{t(choiceLabel(choice.action))}
					{#if choice.ids.length < selected.length}
						<span class="text-fg-muted tabular-nums">({choice.ids.length})</span>
					{/if}
				</button>
			{/each}
		{/if}
	</div>

	{#if confirming && !running}
		<div class="grid gap-2 border-t border-border pt-3">
			<p class="max-w-3xl text-sm">{description}</p>
			<ul class="grid gap-0.5 text-xs text-fg-muted">
				{#each sample as item (item.id)}
					<li class="[overflow-wrap:anywhere]">· {releaseOf(item) ?? nameOf(item)}</li>
				{/each}
				{#if confirming.ids.length > sample.length}
					<li>
						{t('interventions.bulk.confirm.others', {
							count: confirming.ids.length - sample.length
						})}
					</li>
				{/if}
			</ul>
			{#if mustCheck}
				<label class="flex max-w-3xl items-start gap-2 text-sm">
					<input type="checkbox" bind:checked class="mt-0.5 size-4 shrink-0" />
					<span>{t('interventions.bulk.confirm.unmatched', { count: unmatched })}</span>
				</label>
			{/if}
			<span class="flex flex-wrap gap-2">
				<button
					type="button"
					class={button.danger}
					disabled={mustCheck && !checked}
					onclick={() => confirming && run(confirming)}
				>
					{t('interventions.bulk.confirm.now', {
						action: t(choiceLabel(confirming.action)),
						count: confirming.ids.length
					})}
				</button>
				<button type="button" class={button.quiet} onclick={() => (confirming = null)}>
					{t('interventions.cancel')}
				</button>
			</span>
		</div>
	{/if}

	{#if report}
		<div class="grid gap-1 border-t border-border pt-3 text-sm" role="status">
			<p>
				{t('interventions.bulk.report', {
					action: t(choiceLabel(report.action)),
					done: report.done
				})}
			</p>
			{#if report.notOk.length > 0}
				<p class="text-warn">
					{t('interventions.bulk.notOk', { names: report.notOk.join(', ') })}
				</p>
			{/if}
			{#if report.failed.length > 0}
				<p class="font-semibold text-danger">
					{t('interventions.bulk.failed', { count: report.failed.length })}
				</p>
				<ul class="grid gap-0.5 text-xs text-danger">
					{#each report.failed as one (one.id)}
						<li class="[overflow-wrap:anywhere]">· {one.text}</li>
					{/each}
				</ul>
			{/if}
		</div>
	{/if}
</div>
