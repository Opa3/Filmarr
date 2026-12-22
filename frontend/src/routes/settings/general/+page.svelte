<script lang="ts">
	import Card from '#lib/components/Card.svelte';
	import PaletteChoice from '#lib/components/PaletteChoice.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { bookSettings } from '#lib/books/settings.ts';
	import { i18n, localeNames, locales, t } from '#lib/i18n/index.svelte.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import { general } from '#lib/settings/general.ts';
	import { palette, theme, themes } from '#lib/theme.svelte.ts';

	const paletteLabelId = $props.id();
</script>

<Card id="settings-display" title={t('settings.display.title')} text={t('settings.display.text')}>
	<div class="grid max-w-md grid-cols-[minmax(0,1fr)] gap-4">
		<Segmented
			label={t('language.label')}
			value={i18n.locale}
			options={locales.map((locale) => ({ value: locale, label: localeNames[locale] }))}
			onchange={(locale) => (i18n.locale = locale)}
		/>
		<Segmented
			label={t('theme.label')}
			value={theme.current}
			options={themes.map((option) => ({ value: option, label: t(`theme.short.${option}`) }))}
			onchange={(option) => (theme.current = option)}
		/>
	</div>
	<div class="grid gap-1.5">
		<p id={paletteLabelId} class="text-xs font-semibold text-fg-muted">{t('palette.label')}</p>
		<PaletteChoice
			labelledby={paletteLabelId}
			value={palette.current}
			onchange={(choice) => (palette.current = choice)}
		/>
	</div>
</Card>

<SectionForm def={general} />

<SectionForm def={bookSettings} />
