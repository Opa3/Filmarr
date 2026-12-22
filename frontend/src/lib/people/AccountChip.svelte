<script lang="ts">
	import type { PersonAccount } from '#lib/api/people.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import X from '@lucide/svelte/icons/x';
	import { accountName, accountNotes } from './accounts.ts';

	/** One account as a quiet tag: kind, name, what is special; with `onremove` a cross. */
	let { account, onremove }: { account: PersonAccount; onremove?: () => void } = $props();

	const notes = $derived(accountNotes(account));
</script>

<span
	class={[
		'inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-[5px] border border-border bg-surface px-2 py-0.5 text-xs',
		account.gone && 'text-fg-muted'
	]}
>
	<span class="shrink-0 font-semibold text-fg-muted">{t(`people.kind.${account.kind}`)}</span>
	<span class="truncate font-medium">{account.label}</span>
	{#if notes.length > 0}
		<span class="shrink-0 text-fg-muted">· {notes.join(' · ')}</span>
	{/if}
	{#if onremove}
		<button
			type="button"
			onclick={onremove}
			class="-mr-1 shrink-0 rounded p-0.5 text-fg-muted hover:bg-surface-sunken hover:text-fg"
			aria-label={t('people.account.remove', { account: accountName(account) })}
		>
			<X class="size-3" />
		</button>
	{/if}
</span>
