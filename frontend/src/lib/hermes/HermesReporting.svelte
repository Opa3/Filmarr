<script lang="ts">
	import type { HermesReportSettings } from '#lib/api/hermes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import HermesReports from './HermesReports.svelte';
	import { hermesReports } from './reports.ts';

	/**
	 * What Filmarr reports to Hermes by itself (docs/hermes.md): the address of the route in
	 * Hermes with the switch, and the secret with the entry for Hermes's config.yaml. On
	 * Einstellungen → Hermes and in the setup assistant; the page loads the values.
	 */
	let { reports = $bindable() }: { reports: HermesReportSettings } = $props();
</script>

<SectionForm def={hermesReports} initial={reports}>
	<!-- eslint-disable-next-line @typescript-eslint/no-unused-vars -->
	{#snippet after(saved, form)}
		{#if form.flags.enabled && (!reports.webhook_secret_set || !form.text.webhook_url?.trim())}
			<div class="grid gap-2 text-sm text-warn" role="status">
				{#if !form.text.webhook_url?.trim()}<p>{t('hermes.reports.warn.noUrl')}</p>{/if}
				{#if !reports.webhook_secret_set}<p>{t('hermes.reports.warn.noSecret')}</p>{/if}
			</div>
		{/if}
	{/snippet}
</SectionForm>

<HermesReports bind:secretSet={reports.webhook_secret_set} />
