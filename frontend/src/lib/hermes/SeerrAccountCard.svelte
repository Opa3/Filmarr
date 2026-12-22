<script lang="ts">
	import {
		accountLabel,
		getSeerrAccounts,
		setSeerrAccount,
		type SeerrAccounts
	} from '#lib/api/hermes.ts';
	import Card from '#lib/components/Card.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { onMount } from 'svelte';
	import { describeProblem } from './problem.ts';

	/**
	 * The person of Seerr every request of the agent is made for, chosen from the people Seerr
	 * names: no free number. Saved on its own, apart from the form above.
	 */
	let { accountId = $bindable() }: { accountId: number | null } = $props();

	let found = $state<SeerrAccounts | null>(null);
	let loadProblem = $state('');
	/** The choice in the list, as the value of the select (`''`: none). */
	let chosen = $state('');
	let saving = $state(false);
	let justSaved = $state(false);
	let problem = $state('');

	async function load(): Promise<void> {
		loadProblem = '';
		try {
			found = await getSeerrAccounts();
		} catch (cause) {
			loadProblem = describeProblem(cause);
		}
	}

	onMount(() => {
		chosen = accountId === null ? '' : String(accountId);
		void load();
	});

	const accounts = $derived(found?.accounts ?? []);
	/** The account saved before is not among the people of Seerr any more. */
	const gone = $derived(accountId !== null && !accounts.some((item) => item.id === accountId));
	const picked = $derived(accounts.find((item) => String(item.id) === chosen));
	const dirty = $derived(chosen !== (accountId === null ? '' : String(accountId)));

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (!dirty || saving) return;
		saving = true;
		problem = '';
		justSaved = false;
		try {
			const saved = await setSeerrAccount(chosen === '' ? null : Number(chosen));
			accountId = saved.seerr_user_id;
			justSaved = true;
		} catch (cause) {
			problem = describeProblem(cause);
		} finally {
			saving = false;
		}
	}
</script>

<Card title={t('hermes.account.title')} text={t('hermes.account.text')}>
	{#if loadProblem}
		<div class="grid justify-items-start gap-3" role="alert">
			<p class="text-danger">{loadProblem}</p>
			<button type="button" onclick={load} class={button.secondary}>{t('common.retry')}</button>
		</div>
	{:else if found === null}
		<p class="text-fg-muted">{t('common.loading')}</p>
	{:else if found.state === 'no_connection'}
		<p class="text-sm text-fg-muted">
			{t('hermes.account.noConnection')}
			<a href={resolve('/settings/connections')} class="link">{t('hermes.account.connections')}</a>
		</p>
	{:else if found.state === 'error'}
		<div class="grid justify-items-start gap-3" role="alert">
			<p class="text-sm text-danger">{t('hermes.account.error', { message: found.message })}</p>
			<button type="button" onclick={load} class={button.secondary}>{t('common.retry')}</button>
		</div>
	{:else}
		<form onsubmit={save} class="grid max-w-md grid-cols-[minmax(0,1fr)] gap-4">
			<label class="grid gap-1">
				<span class="text-sm font-medium">{t('hermes.account.label')}</span>
				<select
					bind:value={chosen}
					onchange={() => (justSaved = false)}
					class={input}
					aria-describedby="hermes-account-hint"
				>
					<option value="">{t('hermes.account.none')}</option>
					{#if gone}
						<option value={String(accountId)}
							>{t('hermes.account.gone', { id: accountId ?? 0 })}</option
						>
					{/if}
					{#each accounts as account (account.id)}
						<option value={String(account.id)}>
							{accountLabel(account)}{account.is_admin
								? ` · ${t('hermes.account.admin')}`
								: ''}{account.can_request ? '' : ` · ${t('hermes.account.mayNotRequest')}`}
						</option>
					{/each}
				</select>
				<span id="hermes-account-hint" class="text-sm text-fg-muted"
					>{t('hermes.account.hint')}</span
				>
			</label>

			{#if picked && !picked.can_request}
				<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
					{t('hermes.account.cannotRequest')}
				</p>
			{/if}

			<div class="flex flex-wrap items-center gap-3">
				<button type="submit" disabled={!dirty || saving} class={button.primary}>
					{saving ? t('settings.saving') : t('settings.save')}
				</button>
				<span class="text-sm" aria-live="polite">
					{#if problem}
						<span class="text-danger">{problem}</span>
					{:else if justSaved && !dirty}
						<span class="text-ok">{t('settings.saved')}</span>
					{/if}
				</span>
			</div>
		</form>
	{/if}
</Card>
