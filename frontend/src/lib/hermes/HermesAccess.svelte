<script lang="ts">
	import type { HermesSettings, HermesStatus } from '#lib/api/hermes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import HermesSetup from './HermesSetup.svelte';
	import SeerrAccountCard from './SeerrAccountCard.svelte';
	import { hermes } from './settings.ts';

	/**
	 * How Hermes gets in (docs/hermes.md): the switch and the language, the Seerr account for its
	 * requests, and the token with the entry for Hermes's config.yaml. On Einstellungen → Hermes
	 * and in the setup assistant; the page loads the values.
	 */
	let {
		settings = $bindable(),
		status = $bindable()
	}: { settings: HermesSettings; status: HermesStatus } = $props();
</script>

<SectionForm def={hermes} initial={settings}>
	<!-- The saved values are not needed: the warnings follow the switch in the form. -->
	<!-- eslint-disable-next-line @typescript-eslint/no-unused-vars -->
	{#snippet after(saved, form)}
		{#if form.flags.enabled && (!status.token_set || settings.seerr_user_id === null)}
			<div class="grid gap-2 text-sm text-warn" role="status">
				{#if !status.token_set}<p>{t('hermes.warn.noToken')}</p>{/if}
				{#if settings.seerr_user_id === null}<p>{t('hermes.warn.noAccount')}</p>{/if}
			</div>
		{/if}
	{/snippet}
</SectionForm>

<SeerrAccountCard bind:accountId={settings.seerr_user_id} />

<HermesSetup address={status.mcp_url} bind:tokenSet={status.token_set} />
