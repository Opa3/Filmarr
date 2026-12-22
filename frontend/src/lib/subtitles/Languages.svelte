<script lang="ts">
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { languageText } from './words.ts';

	/** Languages as quiet tags (`Deutsch`, `Englisch (erzwungen)`). */
	let { languages, label }: { languages: readonly string[]; label?: string } = $props();

	const variants = $derived({
		forced: t('subtitles.variant.forced'),
		hi: t('subtitles.variant.hi')
	});
</script>

<ul class="flex min-w-0 flex-wrap gap-1" aria-label={label}>
	{#each languages as language (language)}
		<li
			class="rounded-[5px] border border-border bg-surface-raised px-1.5 py-0.5 text-xs font-medium whitespace-nowrap"
		>
			{languageText(language, i18n.locale, variants)}
		</li>
	{/each}
</ul>
