<script lang="ts">
	import { failureOf, previewImport, type ImportFile } from '#lib/api/interventions.ts';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { failureText } from './options.ts';

	/**
	 * The files of the finished download and which of them "import" takes, as what, despite the
	 * reasons the service gave. Nothing is imported before the button below the list.
	 */
	let {
		interventionId,
		busy = false,
		onimport,
		oncancel
	}: {
		interventionId: number;
		busy?: boolean;
		onimport: () => void;
		oncancel: () => void;
	} = $props();

	let files = $state<ImportFile[] | null>(null);
	let problem = $state<Text | null>(null);

	$effect(() => {
		const id = interventionId;
		files = null;
		problem = null;
		previewImport(id).then(
			(found) => (files = found),
			(error: unknown) => (problem = failureText(failureOf(error)))
		);
	});

	const chosen = $derived(files?.filter((file) => file.chosen).length ?? 0);
	/** Importing deletes existing files, also better ones, so the button says it. */
	const replacing = $derived(files?.some((file) => file.chosen && file.replaces.length > 0));
</script>

<div class="grid min-w-0 gap-3">
	<h3 class="text-sm font-semibold">{t('interventions.import.title')}</h3>
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
	{:else if !files}
		<p class="text-sm text-fg-muted" role="status">{t('interventions.loading')}</p>
	{:else if files.length === 0}
		<p class="text-sm text-fg-muted">{t('interventions.import.none')}</p>
	{:else}
		<ul class="grid divide-y divide-border rounded-md border border-border bg-surface">
			{#each files as file (file.name)}
				<li class={['grid gap-0.5 px-3 py-2.5 text-sm', !file.chosen && 'text-fg-muted']}>
					<span class="font-medium [overflow-wrap:anywhere]">{file.name}</span>
					<span class="flex flex-wrap gap-x-2 text-xs text-fg-muted">
						<span class={file.chosen ? 'font-semibold text-fg' : ''}>
							{file.chosen
								? t('interventions.import.as', { target: file.target ?? '–' })
								: t('interventions.import.skipped')}
						</span>
						{#if file.quality}<span>{file.quality}</span>{/if}
						<span>{formatBytes(file.size_bytes, i18n.locale)}</span>
					</span>
					{#if file.chosen}
						{#each file.replaces as old, index (index)}
							<span class="text-xs font-semibold text-warn">
								{t('interventions.import.replaces', {
									file: [old.quality, formatBytes(old.size_bytes, i18n.locale)]
										.filter(Boolean)
										.join(', ')
								})}
							</span>
						{/each}
					{/if}
					{#if file.rejections.length > 0}
						<ul class="grid gap-0.5 text-xs [overflow-wrap:anywhere] text-fg-muted">
							{#each file.rejections as rejection, index (index)}<li>{rejection}</li>{/each}
						</ul>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
	<span class="flex flex-wrap gap-2">
		<button type="button" class={button.primary} disabled={busy || chosen === 0} onclick={onimport}
			>{t(replacing ? 'interventions.import.replace' : 'interventions.import.run')}</button
		>
		<button type="button" class={button.quiet} disabled={busy} onclick={oncancel}
			>{t('interventions.cancel')}</button
		>
	</span>
</div>
