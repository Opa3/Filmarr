<script lang="ts">
	import type { Problem, Step, StepState } from '#lib/api/titles.ts';
	import type { Tone } from '#lib/components/tone.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { Check, Minus, X } from '@lucide/svelte';
	import { problemTone, stageLabel, stepLabel } from './status.ts';

	/**
	 * The track of a title: request, approval, release, download, import, Jellyfin, subtitles.
	 * Side by side on a wide screen, one below the other on a phone; a line in the colour of
	 * each step's state joins them.
	 */
	let { steps, problem = null }: { steps: readonly Step[]; problem?: Problem | null } = $props();

	/** A stuck title: its current step is where it hangs, in the colour of the problem. */
	const stuck = $derived<Tone | null>(problem ? problemTone[problem] : null);
	const stuckLine: Partial<Record<Tone, string>> = { warn: 'border-warn', danger: 'border-danger' };
	const stuckMark: Partial<Record<Tone, string>> = {
		warn: 'border-warn bg-warn',
		danger: 'border-danger bg-danger'
	};

	function lineOf(state: StepState): string {
		return (state === 'current' && stuck && stuckLine[stuck]) || line[state];
	}
	function markOf(state: StepState): string {
		return (state === 'current' && stuck && stuckMark[stuck]) || mark[state];
	}
	function wordOf(step: Step): string {
		const word = t(
			step.state === 'current' && stuck ? 'titles.step.stuck' : stepLabel(step.stage, step.state)
		);
		if (step.total === null || step.total <= 0) return word;
		return `${word} · ${t('titles.step.count', { done: step.done ?? 0, total: step.total })}`;
	}

	const line: Record<StepState, string> = {
		done: 'border-ok',
		current: 'border-info',
		failed: 'border-danger',
		pending: 'border-border',
		skipped: 'border-border'
	};
	const mark: Record<StepState, string> = {
		done: 'border-ok bg-ok text-accent-fg',
		current: 'border-info bg-info',
		failed: 'border-danger bg-danger text-accent-fg',
		pending: 'border-border-strong bg-surface-raised',
		skipped: 'border-border bg-surface-raised text-fg-faint'
	};
</script>

<ol
	class="grid grid-cols-[minmax(0,1fr)] gap-0 sm:grid-cols-[repeat(auto-fit,minmax(6.5rem,1fr))] sm:gap-2"
>
	{#each steps as step (step.stage)}
		<li
			class={[
				'grid min-w-0 grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 border-l-2 py-2 pl-3 sm:block sm:border-t-2 sm:border-l-0 sm:pt-3 sm:pb-0 sm:pl-0',
				lineOf(step.state)
			]}
		>
			<span
				class={[
					'mt-0.5 grid size-5 place-items-center rounded-full border-2 sm:mb-2',
					markOf(step.state)
				]}
				aria-hidden="true"
			>
				{#if step.state === 'done'}
					<Check class="size-3" strokeWidth={3} />
				{:else if step.state === 'failed'}
					<X class="size-3" strokeWidth={3} />
				{:else if step.state === 'skipped'}
					<Minus class="size-3" strokeWidth={3} />
				{/if}
			</span>
			<span class="grid min-w-0 gap-0.5">
				<span
					class={[
						'text-sm font-semibold',
						(step.state === 'pending' || step.state === 'skipped') && 'text-fg-muted'
					]}>{t(stageLabel[step.stage])}</span
				>
				<span class="text-xs text-fg-muted">{wordOf(step)}</span>
				{#if step.at && step.state !== 'pending'}
					<time
						class="text-xs text-fg-muted"
						datetime={step.at}
						title={formatDateTime(step.at, i18n.locale)}
						>{formatRelative(step.at, i18n.locale)}</time
					>
				{/if}
			</span>
		</li>
	{/each}
</ol>
