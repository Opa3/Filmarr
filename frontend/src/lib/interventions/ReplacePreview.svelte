<script lang="ts">
	import { failureOf, previewReplacement, type Replacement } from '#lib/api/interventions.ts';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { failureText } from './options.ts';

	/**
	 * What "delete and search again" is about to do: the file that goes, the release that is
	 * blocked, and what is missing until another one is there. Nothing happens before the
	 * button, and it names the file that was looked at, so no other one can go.
	 */
	let {
		interventionId,
		service,
		busy = false,
		onreplace,
		oncancel
	}: {
		interventionId: number;
		/** Radarr or Sonarr. */
		service: string;
		busy?: boolean;
		onreplace: (fileId: number | null) => void;
		oncancel: () => void;
	} = $props();

	let found = $state<Replacement | null>(null);
	let problem = $state<Text | null>(null);

	$effect(() => {
		const id = interventionId;
		found = null;
		problem = null;
		previewReplacement(id).then(
			(answer) => (found = answer),
			(error: unknown) => (problem = failureText(failureOf(error)))
		);
	});

	const file = $derived(found?.file ?? null);
</script>

<div class="grid min-w-0 gap-3">
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
	{:else if !found}
		<p class="text-sm text-fg-muted" role="status">{t('interventions.loading')}</p>
	{:else}
		<dl
			class="grid max-w-3xl min-w-0 divide-y divide-border rounded-md border border-border bg-surface text-sm"
		>
			<div class="grid gap-0.5 px-3 py-2.5">
				<dt class="text-xs font-semibold text-fg-muted">{t('interventions.replace.file')}</dt>
				{#if file}
					<dd class="font-medium [overflow-wrap:anywhere]">
						{file.name ?? t('interventions.replace.fileUnnamed')}
					</dd>
					<dd class="flex flex-wrap gap-x-2 text-xs text-fg-muted">
						{#if file.episodes.length > 0}<span>{file.episodes.join(', ')}</span>{/if}
						{#if file.quality}<span>{file.quality}</span>{/if}
						{#if file.size_bytes > 0}<span>{formatBytes(file.size_bytes, i18n.locale)}</span>{/if}
					</dd>
				{:else}
					<dd>{t('interventions.replace.noFile')}</dd>
				{/if}
			</div>
			<div class="grid gap-0.5 px-3 py-2.5">
				<dt class="text-xs font-semibold text-fg-muted">{t('interventions.replace.release')}</dt>
				{#if found.release}
					<dd class="font-medium [overflow-wrap:anywhere]">{found.release}</dd>
				{/if}
				{#if !found.blocks}
					<dd class={found.release ? 'text-xs text-fg-muted' : 'text-warn'}>
						{found.release
							? t('interventions.replace.alreadyBlocked')
							: t('interventions.replace.unknownRelease', { service })}
					</dd>
				{/if}
			</div>
		</dl>
		<p class="max-w-3xl text-sm">
			{#if file && file.episodes.length > 1}
				{t('interventions.replace.textEpisodes', { service })}
			{:else if file}
				{t('interventions.replace.text', { service })}
			{:else}
				{t('interventions.replace.textNoFile', { service })}
			{/if}
		</p>
	{/if}
	<span class="flex flex-wrap gap-2">
		<button
			type="button"
			class={file || !found ? button.danger : button.primary}
			disabled={busy || !found}
			onclick={() => onreplace(file?.id ?? null)}
			>{t(file || !found ? 'interventions.replace.now' : 'interventions.replace.searchNow')}</button
		>
		<button type="button" class={button.quiet} disabled={busy} onclick={oncancel}
			>{t('interventions.cancel')}</button
		>
	</span>
</div>
