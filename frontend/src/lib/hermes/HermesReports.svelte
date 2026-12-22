<script lang="ts">
	import { createReportSecret } from '#lib/api/hermes.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.ts';
	import CodeBlock from './CodeBlock.svelte';
	import { describeProblem } from './problem.ts';
	import { routeSnippet } from './snippets.ts';

	/**
	 * The route of the reports in Hermes (docs/hermes.md): the secret Filmarr signs with and the
	 * entry for `~/.hermes/config.yaml`. Filmarr makes the secret and keeps it encrypted; it is
	 * shown once, right after it was made. Replacing it takes a second click, because Hermes
	 * refuses every report until its route has the new one.
	 */
	let { secretSet = $bindable() }: { secretSet: boolean } = $props();

	/** The secret just made, until the page is left. */
	let created = $state<string | null>(null);
	let confirming = $state(false);
	let busy = $state(false);
	let problem = $state('');

	async function create(): Promise<void> {
		if (busy) return;
		busy = true;
		problem = '';
		try {
			created = await createReportSecret();
			secretSet = true;
		} catch (cause) {
			problem = describeProblem(cause);
		} finally {
			busy = false;
			confirming = false;
		}
	}

	const snippet = $derived(routeSnippet(created));
	const steps: MessageKey[] = [
		'hermes.route.steps.1',
		'hermes.route.steps.2',
		'hermes.route.steps.3',
		'hermes.route.steps.4',
		'hermes.route.steps.5'
	];
</script>

<Card title={t('hermes.route.title')} text={t('hermes.route.text')}>
	<div class="grid gap-3">
		{#if created}
			<CopyField label={t('hermes.secret.created')} value={created} />
		{:else}
			<p class="text-sm text-fg-muted">
				{secretSet ? t('hermes.secret.set') : t('hermes.secret.none')}
			</p>
		{/if}

		<div class="flex flex-wrap items-center gap-2">
			{#if confirming}
				<button type="button" disabled={busy} onclick={create} class={button.danger}>
					{t('hermes.secret.replaceConfirm')}
				</button>
				<button type="button" onclick={() => (confirming = false)} class={button.quiet}>
					{t('hermes.secret.keep')}
				</button>
			{:else if secretSet}
				<button
					type="button"
					disabled={busy}
					onclick={() => (confirming = true)}
					class={button.secondary}
				>
					{t('hermes.secret.replace')}
				</button>
			{:else}
				<button type="button" disabled={busy} onclick={create} class={button.primary}>
					{t('hermes.secret.create')}
				</button>
			{/if}
		</div>

		<div class="grid gap-0.5 text-sm empty:hidden" aria-live="polite">
			{#if confirming}
				<p class="text-warn">{t('hermes.secret.replaceHint')}</p>
			{:else if problem}
				<p class="text-danger">{problem}</p>
			{/if}
		</div>
	</div>

	<div class="grid gap-1 border-t border-border pt-4">
		<CodeBlock label={t('hermes.route.snippet')} text={snippet} />
		<p class="text-sm text-fg-muted">
			{created ? t('hermes.route.withSecret') : t('hermes.route.placeholder')}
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
