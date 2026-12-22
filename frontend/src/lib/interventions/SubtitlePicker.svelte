<script lang="ts">
	import { failureOf, searchSubtitles, type SubtitleHit } from '#lib/api/interventions.ts';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { scorePercent } from '#lib/subtitles/words.ts';
	import { failureText } from './options.ts';

	/** What the subtitle providers have for a film; one of them is loaded by its button. */
	let {
		interventionId,
		busy = false,
		onpick
	}: {
		interventionId: number;
		busy?: boolean;
		onpick: (hit: SubtitleHit) => void;
	} = $props();

	let hits = $state<SubtitleHit[] | null>(null);
	let problem = $state<Text | null>(null);

	$effect(() => {
		const id = interventionId;
		hits = null;
		problem = null;
		searchSubtitles(id).then(
			(found) => (hits = [...found].sort((a, b) => b.score - a.score)),
			(error: unknown) => (problem = failureText(failureOf(error)))
		);
	});
</script>

<div class="grid min-w-0 gap-3">
	<h3 class="text-sm font-semibold">{t('interventions.subtitles.title')}</h3>
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
	{:else if !hits}
		<p class="text-sm text-fg-muted" role="status">{t('interventions.subtitles.searching')}</p>
	{:else if hits.length === 0}
		<p class="text-sm text-fg-muted">{t('interventions.subtitles.none')}</p>
	{:else}
		<ul class="grid divide-y divide-border rounded-md border border-border bg-surface">
			{#each hits as hit (hit.id)}
				<li class="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-2 px-3 py-2.5">
					<div class="grid min-w-0 flex-[1_1_16rem] gap-0.5 text-sm">
						<span class="font-medium">
							{hit.language} · {hit.provider}
							<span class="text-xs font-normal text-fg-muted"
								>{t('interventions.subtitles.score', { score: scorePercent(hit.score) })}</span
							>
						</span>
						{#if hit.release_names.length > 0}
							<span class="text-xs [overflow-wrap:anywhere] text-fg-muted"
								>{hit.release_names.join(', ')}</span
							>
						{/if}
					</div>
					<button
						type="button"
						class={[button.smallSecondary, 'ml-auto']}
						disabled={busy}
						onclick={() => onpick(hit)}>{t('interventions.subtitles.take')}</button
					>
				</li>
			{/each}
		</ul>
	{/if}
</div>
