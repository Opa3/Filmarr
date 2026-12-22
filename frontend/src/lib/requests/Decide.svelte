<script lang="ts">
	import {
		approveRequest,
		decisionProblem,
		declineRequest,
		type Decision
	} from '#lib/api/requests.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { Check, X } from '@lucide/svelte';
	import { decisionText } from './decide.ts';

	/**
	 * Approve or decline a waiting request. Approving is one click; declining asks for a reason
	 * first (it may stay empty), which goes into Filmarr's history: Seerr keeps none.
	 */
	let {
		requestId,
		name,
		ondecided
	}: {
		requestId: number;
		/** The title, for the labels of the buttons. */
		name: string;
		ondecided: (decision: Decision) => void;
	} = $props();

	let declining = $state(false);
	let reason = $state('');
	let busy = $state(false);
	let problem = $state<Text | null>(null);
	const reasonId = $props.id();

	async function decide(action: () => Promise<Decision>): Promise<void> {
		busy = true;
		problem = null;
		try {
			const decision = await action();
			declining = false;
			reason = '';
			ondecided(decision);
		} catch (error) {
			problem = decisionText(decisionProblem(error));
		} finally {
			busy = false;
		}
	}
</script>

<!-- Readers decide nothing (docs/personen.md#leser). -->
{#if !access.readOnly}
	<div class="grid min-w-0 justify-items-start gap-2">
		{#if declining}
			<form
				class="grid w-full max-w-sm gap-2"
				onsubmit={(event) => {
					event.preventDefault();
					void decide(() => declineRequest(requestId, reason));
				}}
			>
				<label for={reasonId} class="text-xs font-semibold text-fg-muted"
					>{t('requests.decide.reason')}</label
				>
				<input
					id={reasonId}
					class={[input, 'w-full']}
					bind:value={reason}
					maxlength={500}
					placeholder={t('requests.decide.reasonPlaceholder')}
					autocomplete="off"
				/>
				<span class="flex flex-wrap gap-2">
					<button type="submit" class={button.smallDanger} disabled={busy}
						>{t('requests.decide.declineNow')}</button
					>
					<button
						type="button"
						class={button.smallQuiet}
						disabled={busy}
						onclick={() => {
							declining = false;
							problem = null;
						}}>{t('requests.decide.cancel')}</button
					>
				</span>
			</form>
		{:else}
			<span class="flex flex-wrap gap-2">
				<button
					type="button"
					class={[button.smallSecondary, 'inline-flex items-center gap-1']}
					disabled={busy}
					aria-label={t('requests.decide.approveTitle', { name })}
					onclick={() => decide(() => approveRequest(requestId))}
					><Check class="size-3.5" aria-hidden="true" />{t('requests.decide.approve')}</button
				>
				<button
					type="button"
					class={[button.smallSecondary, 'inline-flex items-center gap-1']}
					disabled={busy}
					aria-label={t('requests.decide.declineTitle', { name })}
					onclick={() => {
						declining = true;
						problem = null;
					}}><X class="size-3.5" aria-hidden="true" />{t('requests.decide.decline')}</button
				>
			</span>
		{/if}
		{#if problem}
			<p class="max-w-sm text-xs text-danger" role="alert">{t(problem.key, problem.params)}</p>
		{/if}
	</div>
{/if}
