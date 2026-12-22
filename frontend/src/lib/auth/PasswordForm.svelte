<script lang="ts">
	import { changePassword } from '#lib/api/auth.ts';
	import Card from '#lib/components/Card.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { authProblem, codeText } from './errors.ts';

	/**
	 * The password of the local admin account, the way in when Keycloak cannot be reached. Who
	 * is logged in via Keycloak sets a new one without the old one (that is how a forgotten
	 * password is replaced).
	 */
	let {
		username,
		needsCurrent,
		providerName
	}: {
		/** Name of the local admin account. */
		username: string;
		/** The current password is asked for: always, except after a login via Keycloak. */
		needsCurrent: boolean;
		providerName: string;
	} = $props();

	let current = $state('');
	let next = $state('');
	let repeat = $state('');
	let busy = $state(false);
	let problem = $state('');
	let changed = $state(false);
	const id = $props.id();

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (busy) return;
		changed = false;
		problem = '';
		if (next !== repeat) {
			problem = t(codeText('mismatch').key);
			return;
		}
		busy = true;
		try {
			await changePassword(needsCurrent ? current : null, next);
			current = next = repeat = '';
			changed = true;
		} catch (cause) {
			const text = authProblem(cause);
			problem = t(text.key, text.params);
		} finally {
			busy = false;
		}
	}
</script>

<Card
	id="security-account"
	title={t('security.account.title')}
	text={t('security.account.text', { name: username })}
>
	<form onsubmit={submit} class="grid max-w-md grid-cols-[minmax(0,1fr)] gap-4">
		<!-- Lets a password manager file the new password under the right account. -->
		<input type="text" value={username} autocomplete="username" hidden readonly />
		{#if needsCurrent}
			<div class="grid gap-1">
				<label for={`${id}-current`} class="text-sm font-medium">
					{t('security.account.current')}
				</label>
				<input
					id={`${id}-current`}
					type="password"
					bind:value={current}
					required
					autocomplete="current-password"
					class={input}
				/>
			</div>
		{:else}
			<p class="text-sm text-fg-muted">
				{t('security.account.oidcHint', { provider: providerName })}
			</p>
		{/if}
		<div class="grid gap-1">
			<label for={`${id}-new`} class="text-sm font-medium">{t('security.account.new')}</label>
			<input
				id={`${id}-new`}
				type="password"
				bind:value={next}
				required
				autocomplete="new-password"
				aria-describedby={`${id}-rules`}
				class={input}
			/>
			<p id={`${id}-rules`} class="text-sm text-fg-muted">{t('auth.passwordRules')}</p>
		</div>
		<div class="grid gap-1">
			<label for={`${id}-repeat`} class="text-sm font-medium">
				{t('security.account.repeat')}
			</label>
			<input
				id={`${id}-repeat`}
				type="password"
				bind:value={repeat}
				required
				autocomplete="new-password"
				class={input}
			/>
		</div>
		<div class="flex flex-wrap items-center gap-2">
			<button type="submit" disabled={busy} class={button.primary}>
				{t('security.account.submit')}
			</button>
			<p class="text-sm" aria-live="polite">
				{#if problem}
					<span class="text-danger">{problem}</span>
				{:else if changed}
					<span class="text-ok">{t('security.account.changed')}</span>
				{/if}
			</p>
		</div>
	</form>
</Card>
