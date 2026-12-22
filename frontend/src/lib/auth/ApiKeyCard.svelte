<script lang="ts">
	import { createApiKey, deleteApiKey } from '#lib/api/auth.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { authProblem } from './errors.ts';

	/**
	 * The API key for scripts and other services (header `X-Api-Key`). Filmarr keeps a hash
	 * only, so a new key is shown once, right after it was made. Replacing and deleting take a
	 * second click: whatever uses the old key stops working.
	 */
	let { isSet = $bindable() }: { isSet: boolean } = $props();

	/** The key just made, until the page is left. */
	let created = $state<string | null>(null);
	let confirming = $state<'replace' | 'delete' | null>(null);
	let busy = $state(false);
	let problem = $state('');

	async function run(action: () => Promise<void>): Promise<void> {
		if (busy) return;
		busy = true;
		problem = '';
		try {
			await action();
		} catch (cause) {
			const text = authProblem(cause);
			problem = t(text.key, text.params);
		} finally {
			busy = false;
			confirming = null;
		}
	}

	function create(): Promise<void> {
		return run(async () => {
			created = await createApiKey();
			isSet = true;
		});
	}

	function remove(): Promise<void> {
		return run(async () => {
			await deleteApiKey();
			created = null;
			isSet = false;
		});
	}
</script>

<Card id="security-api-key" title={t('security.apiKey.title')} text={t('security.apiKey.text')}>
	{#if created}
		<CopyField label={t('security.apiKey.created')} value={created} />
	{:else}
		<p class="text-sm text-fg-muted">
			{isSet ? t('security.apiKey.set') : t('security.apiKey.none')}
		</p>
	{/if}

	<div class="flex flex-wrap items-center gap-2">
		{#if confirming === 'replace'}
			<button type="button" disabled={busy} onclick={create} class={button.danger}>
				{t('security.apiKey.replaceConfirm')}
			</button>
			<button type="button" onclick={() => (confirming = null)} class={button.quiet}>
				{t('security.apiKey.keep')}
			</button>
		{:else if confirming === 'delete'}
			<button type="button" disabled={busy} onclick={remove} class={button.danger}>
				{t('security.apiKey.deleteConfirm')}
			</button>
			<button type="button" onclick={() => (confirming = null)} class={button.quiet}>
				{t('security.apiKey.keep')}
			</button>
		{:else if isSet}
			<button
				type="button"
				disabled={busy}
				onclick={() => (confirming = 'replace')}
				class={button.secondary}
			>
				{t('security.apiKey.replace')}
			</button>
			<button
				type="button"
				disabled={busy}
				onclick={() => (confirming = 'delete')}
				class={[button.quiet, 'text-danger hover:text-danger']}
			>
				{t('security.apiKey.delete')}
			</button>
		{:else}
			<button type="button" disabled={busy} onclick={create} class={button.primary}>
				{t('security.apiKey.create')}
			</button>
		{/if}
	</div>

	<div class="grid gap-0.5 text-sm empty:hidden" aria-live="polite">
		{#if confirming === 'replace'}
			<p class="text-warn">{t('security.apiKey.replaceHint')}</p>
		{:else if confirming === 'delete'}
			<p class="text-warn">{t('security.apiKey.deleteHint')}</p>
		{:else if problem}
			<p class="text-danger">{problem}</p>
		{/if}
	</div>
</Card>
