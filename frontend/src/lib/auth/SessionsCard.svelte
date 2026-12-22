<script lang="ts">
	import { revokeSessions } from '#lib/api/auth.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { authProblem } from './errors.ts';

	/** "Überall abmelden": ends every session but this one, at once. */
	let busy = $state(false);
	let problem = $state('');
	let revoked = $state(false);

	async function revoke(): Promise<void> {
		if (busy) return;
		busy = true;
		problem = '';
		revoked = false;
		try {
			await revokeSessions();
			revoked = true;
		} catch (cause) {
			const text = authProblem(cause);
			problem = t(text.key, text.params);
		} finally {
			busy = false;
		}
	}
</script>

<Card
	id="security-sessions"
	title={t('security.sessions.title')}
	text={t('security.sessions.text')}
>
	<div class="flex flex-wrap items-center gap-2">
		<button type="button" disabled={busy} onclick={revoke} class={button.secondary}>
			{t('security.sessions.revoke')}
		</button>
		<p class="text-sm" aria-live="polite">
			{#if problem}
				<span class="text-danger">{problem}</span>
			{:else if revoked}
				<span class="text-ok">{t('security.sessions.revoked')}</span>
			{/if}
		</p>
	</div>
</Card>
