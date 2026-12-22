<script lang="ts">
	import { createHermesToken, deleteHermesToken } from '#lib/api/hermes.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.ts';
	import CodeBlock from './CodeBlock.svelte';
	import { describeProblem } from './problem.ts';
	import { mcpSnippet } from './snippets.ts';

	/**
	 * What an admin enters in Hermes (docs/hermes.md): the address, the token and the entry for
	 * `~/.hermes/config.yaml`. Filmarr keeps a hash of the token only, so a new one is shown
	 * once, right after it was made; replacing and deleting take a second click, because Hermes
	 * stops getting in with the old one.
	 */
	let { address, tokenSet = $bindable() }: { address: string; tokenSet: boolean } = $props();

	/** The token just made, until the page is left. */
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
			problem = describeProblem(cause);
		} finally {
			busy = false;
			confirming = null;
		}
	}

	function create(): Promise<void> {
		return run(async () => {
			created = await createHermesToken();
			tokenSet = true;
		});
	}

	function remove(): Promise<void> {
		return run(async () => {
			await deleteHermesToken();
			created = null;
			tokenSet = false;
		});
	}

	const snippet = $derived(mcpSnippet(address, created));
	const steps: MessageKey[] = [
		'hermes.steps.1',
		'hermes.steps.2',
		'hermes.steps.3',
		'hermes.steps.4',
		'hermes.steps.5',
		'hermes.steps.6'
	];
</script>

<Card title={t('hermes.setup.title')} text={t('hermes.setup.text')}>
	<div class="grid gap-1">
		<CopyField label={t('hermes.setup.address')} value={address} />
		<p class="text-sm text-fg-muted">{t('hermes.setup.addressHint')}</p>
	</div>

	<div class="grid gap-3 border-t border-border pt-4">
		{#if created}
			<CopyField label={t('hermes.token.created')} value={created} />
		{:else}
			<p class="text-sm text-fg-muted">
				{tokenSet ? t('hermes.token.set') : t('hermes.token.none')}
			</p>
		{/if}

		<div class="flex flex-wrap items-center gap-2">
			{#if confirming === 'replace'}
				<button type="button" disabled={busy} onclick={create} class={button.danger}>
					{t('hermes.token.replaceConfirm')}
				</button>
				<button type="button" onclick={() => (confirming = null)} class={button.quiet}>
					{t('hermes.token.keep')}
				</button>
			{:else if confirming === 'delete'}
				<button type="button" disabled={busy} onclick={remove} class={button.danger}>
					{t('hermes.token.deleteConfirm')}
				</button>
				<button type="button" onclick={() => (confirming = null)} class={button.quiet}>
					{t('hermes.token.keep')}
				</button>
			{:else if tokenSet}
				<button
					type="button"
					disabled={busy}
					onclick={() => (confirming = 'replace')}
					class={button.secondary}
				>
					{t('hermes.token.replace')}
				</button>
				<button
					type="button"
					disabled={busy}
					onclick={() => (confirming = 'delete')}
					class={[button.quiet, 'text-danger hover:text-danger']}
				>
					{t('hermes.token.delete')}
				</button>
			{:else}
				<button type="button" disabled={busy} onclick={create} class={button.primary}>
					{t('hermes.token.create')}
				</button>
			{/if}
		</div>

		<div class="grid gap-0.5 text-sm empty:hidden" aria-live="polite">
			{#if confirming === 'replace'}
				<p class="text-warn">{t('hermes.token.replaceHint')}</p>
			{:else if confirming === 'delete'}
				<p class="text-warn">{t('hermes.token.deleteHint')}</p>
			{:else if problem}
				<p class="text-danger">{problem}</p>
			{/if}
		</div>
	</div>

	<div class="grid gap-1 border-t border-border pt-4">
		<CodeBlock label={t('hermes.snippet.title')} text={snippet} />
		<p class="text-sm text-fg-muted">
			{created ? t('hermes.snippet.withToken') : t('hermes.snippet.placeholder')}
		</p>
	</div>

	<div class="grid gap-2 border-t border-border pt-4">
		<h3 class="text-sm font-semibold">{t('hermes.steps.title')}</h3>
		<ol class="grid list-decimal gap-1.5 ps-5 text-sm">
			{#each steps as step (step)}
				<li>{t(step)}</li>
			{/each}
		</ol>
	</div>
</Card>
