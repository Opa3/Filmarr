<script lang="ts">
	import { getPush, removeDevice, type Device, type PushState } from '#lib/api/notifications.ts';
	import { button } from '#lib/components/classes.ts';
	import RowList from '#lib/components/RowList.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import {
		currentSubscription,
		disablePush,
		enablePush,
		madeWith,
		pushSupport,
		type PushSupport
	} from '#lib/push/client.ts';
	import { deviceName, pushProblem, pushSupportText } from '#lib/push/words.ts';
	import { onMount } from 'svelte';

	/**
	 * The browsers that get Web Push: subscribe or unsubscribe this one, and the list of all of
	 * them with a way to unsubscribe each. Sits below the switch of the channel "Web-Push".
	 * `onchange` is called when the list changed, so the page can say whether the channel is
	 * ready.
	 */
	let { onchange }: { onchange?: () => void } = $props();

	let push = $state<PushState | null>(null);
	let support = $state<PushSupport>('unsupported');
	/** The endpoint of this browser's subscription with Filmarr's key, if it has one. */
	let own = $state<string | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	const thisSubscribed = $derived(
		own !== null && (push?.devices.some((device) => device.endpoint === own) ?? false)
	);

	async function ownEndpoint(key: string): Promise<string | null> {
		try {
			const subscription = await currentSubscription();
			return subscription && madeWith(subscription, key) ? subscription.endpoint : null;
		} catch {
			return null;
		}
	}

	async function load(): Promise<void> {
		try {
			push = await getPush();
			own = await ownEndpoint(push.public_key);
		} catch (cause) {
			problem = pushProblem(cause, t);
		}
	}

	onMount(() => {
		support = pushSupport();
		void load();
	});

	async function act(action: () => Promise<unknown>): Promise<void> {
		busy = true;
		problem = null;
		try {
			await action();
		} catch (cause) {
			problem = pushProblem(cause, t);
		} finally {
			busy = false;
			await load();
			onchange?.();
		}
	}

	function subscribe(): Promise<void> {
		return act(async () => {
			if (push) await enablePush(push.public_key, deviceName(navigator.userAgent, t));
		});
	}

	function unsubscribe(): Promise<void> {
		return act(disablePush);
	}

	function remove(device: Device): Promise<void> {
		return act(() => removeDevice(device.id));
	}
</script>

<div class="grid grid-cols-[minmax(0,1fr)] gap-3 border-t border-border pt-4">
	<h3 class="text-sm font-semibold">{t('notifications.push.devices')}</h3>

	{#if support !== 'supported'}
		<p class="text-sm text-fg-muted">{t(pushSupportText[support])}</p>
	{:else if push}
		<div class="flex flex-wrap items-center gap-x-3 gap-y-2">
			{#if thisSubscribed}
				<p class="text-sm">{t('notifications.push.thisSubscribed')}</p>
				<button type="button" onclick={unsubscribe} disabled={busy} class={button.secondary}>
					{t('notifications.push.unsubscribe')}
				</button>
			{:else}
				<button type="button" onclick={subscribe} disabled={busy} class={button.secondary}>
					{busy ? t('notifications.push.subscribing') : t('notifications.push.subscribe')}
				</button>
			{/if}
		</div>
	{/if}

	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{/if}

	{#if push === null && !problem}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if push && push.devices.length === 0}
		<p class="rounded-md border border-dashed border-border px-3 py-4 text-sm text-fg-muted">
			{t('notifications.push.devices.empty')}
		</p>
	{:else if push}
		<RowList framed label={t('notifications.push.devices')}>
			{#each push.devices as device (device.id)}
				{@const name = device.device || t('notifications.push.unnamed')}
				<li class="flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2">
					<div class="grid min-w-0 flex-1 gap-0.5">
						<p class="flex flex-wrap items-center gap-2 font-medium">
							<span class="[overflow-wrap:anywhere]">{name}</span>
							{#if device.endpoint === own}
								<span class="text-xs font-normal text-fg-muted">
									· {t('notifications.push.this')}
								</span>
							{/if}
						</p>
						<p class="text-xs text-fg-muted">
							<time
								datetime={device.created_at}
								title={formatDateTime(device.created_at, i18n.locale)}
							>
								{t('notifications.push.since', {
									login: device.login,
									when: formatRelative(device.created_at, i18n.locale)
								})}
							</time>
							{#if device.last_success_at}
								·
								<time
									datetime={device.last_success_at}
									title={formatDateTime(device.last_success_at, i18n.locale)}
								>
									{t('notifications.push.lastSuccess', {
										when: formatRelative(device.last_success_at, i18n.locale)
									})}
								</time>
							{/if}
						</p>
						{#if device.last_error}
							<p class="font-mono text-xs [overflow-wrap:anywhere] text-danger">
								{device.last_error}
							</p>
						{/if}
					</div>
					<button
						type="button"
						onclick={() => remove(device)}
						disabled={busy}
						aria-label={t('notifications.push.removeLabel', { name })}
						class={button.smallSecondary}
					>
						{t('notifications.push.remove')}
					</button>
				</li>
			{/each}
		</RowList>
	{/if}
</div>
