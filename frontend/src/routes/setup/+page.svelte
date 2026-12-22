<script lang="ts">
	import { markSeen } from '#lib/account/account.svelte.ts';
	import { ApiError } from '#lib/api/client.ts';
	import {
		listConnections,
		listKinds,
		type Connection,
		type ConnectionKind,
		type ConnectionKindInfo
	} from '#lib/api/connections.ts';
	import Card from '#lib/components/Card.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { button } from '#lib/components/classes.ts';
	import ConnectionCard from '#lib/connections/ConnectionCard.svelte';
	import ConnectionDialog from '#lib/connections/ConnectionDialog.svelte';
	import ConnectionForm from '#lib/connections/ConnectionForm.svelte';
	import { isFailing, kindTexts } from '#lib/connections/kinds.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import DoneStep from '#lib/setup/DoneStep.svelte';
	import HermesStep from '#lib/setup/HermesStep.svelte';
	import JellyfinPlugin from '#lib/setup/JellyfinPlugin.svelte';
	import SkillStep from '#lib/setup/SkillStep.svelte';
	import { setupSteps, stepIndex, stepProgress, stepSearch } from '#lib/setup/steps.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { Check } from '@lucide/svelte';
	import { tick } from 'svelte';

	/**
	 * The setup assistant (docs/einfuehrung.md): the services one after the other, each with the
	 * form, the test and the webhook of the page "Verbindungen", then Hermes with the parts of
	 * its tab. The step is in the address (`?step=`), so that "Zurück" of the browser and a
	 * reload keep it. Opens by itself on the overview while there is no connection.
	 */
	const index = $derived(stepIndex(page.url.searchParams.get('step')));
	const step = $derived(setupSteps[index]);
	const last = $derived(index === setupSteps.length - 1);
	const user = $derived(page.data.auth?.user ?? null);

	let kinds = $state<ConnectionKindInfo[]>([]);
	let connections = $state<Connection[]>([]);
	let loaded = $state(false);
	let error = $state<ApiError | null>(null);
	let editing = $state<ConnectionKind | null>(null);
	/** How the services reach Filmarr, for their webhooks: typed once, kept for all of them. */
	let address = $state('');

	const byKind = $derived(new Map(connections.map((connection) => [connection.kind, connection])));
	const infos = $derived(
		(step.kinds ?? []).flatMap((kind) => kinds.filter((info) => info.kind === kind))
	);
	const editingInfo = $derived(kinds.find((info) => info.kind === editing) ?? null);
	const waiting = $derived(
		connections.some((connection) => connection.enabled && connection.state === 'unknown')
	);
	/** A step of services where none is set up yet: going on means skipping it. */
	const untouched = $derived(loaded && stepProgress(step, connections) === 'open');

	async function load(): Promise<void> {
		error = null;
		try {
			[kinds, connections] = await Promise.all([listKinds(), listConnections()]);
			loaded = true;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	async function refresh(): Promise<void> {
		try {
			connections = await listConnections();
		} catch {
			// The next round tries again; the cards keep what they show.
		}
	}

	function changed(kind: ConnectionKind, connection: Connection | null): void {
		const others = connections.filter((entry) => entry.kind !== kind);
		connections = connection ? [...others, connection] : others;
	}

	$effect(() => {
		void load();
	});

	// As on the page "Verbindungen": a new connection gets its first check within seconds.
	$effect(() => {
		if (!loaded) return;
		const timer = setTimeout(refresh, waiting ? 3_000 : 30_000);
		void connections;
		return () => clearTimeout(timer);
	});

	let heading = $state<HTMLHeadingElement | null>(null);

	async function go(to: number): Promise<void> {
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		await goto(`${resolve('/setup')}${stepSearch(setupSteps[to].id)}`);
		await tick();
		heading?.focus({ preventScroll: true });
		window.scrollTo({ top: 0 });
	}

	/** Finished or put aside: it no longer opens by itself (the account keeps that). */
	async function leave(): Promise<void> {
		markSeen('setup', user);
		await goto(resolve('/'));
	}
</script>

<PageHeader title={t('setup.title')}>
	{#snippet actions()}
		<button type="button" onclick={leave} class={button.quiet}>{t('setup.close')}</button>
	{/snippet}
</PageHeader>

<div
	class="grid max-w-5xl grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8 uw:max-w-none"
	data-page="narrow"
>
	<nav aria-label={t('setup.steps.label')} class="hidden lg:block">
		<ol class="sticky top-24 grid gap-0.5">
			{#each setupSteps as item, at (item.id)}
				{@const progress = loaded ? stepProgress(item, connections) : null}
				{@const current = at === index}
				{@const failing = (item.kinds ?? []).some((kind) => {
					const connection = byKind.get(kind);
					return connection !== undefined && isFailing(connection);
				})}
				<li>
					<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
					<a
						href={`${resolve('/setup')}${stepSearch(item.id)}`}
						aria-current={current ? 'step' : undefined}
						class={[
							'flex h-9 items-center gap-2.5 rounded-md px-2.5 text-sm font-semibold',
							current
								? 'bg-surface-hover text-fg'
								: 'text-fg-muted hover:bg-surface-hover hover:text-fg'
						]}
					>
						<span
							class={[
								'flex size-5 shrink-0 items-center justify-center rounded-full border text-[0.6875rem] font-bold tabular-nums',
								failing
									? 'border-danger bg-danger text-surface'
									: progress === 'done'
										? 'border-ok bg-ok text-surface'
										: current
											? 'border-fg text-fg'
											: 'border-border'
							]}
							aria-hidden="true"
						>
							{#if failing}!{:else if progress === 'done'}<Check
									class="size-3"
									strokeWidth={3}
								/>{:else}{at + 1}{/if}
						</span>
						<span class="truncate">{t(item.label)}</span>
						{#if failing}
							<span class="sr-only">({t('setup.mark.failing')})</span>
						{:else if progress === 'done' || progress === 'some'}
							<span class="sr-only">({t(`setup.mark.${progress}`)})</span>
						{/if}
						{#if progress === 'some'}
							<span class="ml-auto size-1.5 shrink-0 rounded-full bg-warn" aria-hidden="true"
							></span>
						{/if}
					</a>
					<!-- eslint-enable svelte/no-navigation-without-resolve -->
				</li>
			{/each}
		</ol>
	</nav>

	<section aria-labelledby="setup-step" class="grid grid-cols-[minmax(0,1fr)] content-start gap-6">
		<div class="grid gap-2">
			<p class="text-xs font-semibold text-fg-muted">
				{t('setup.progress', { step: index + 1, total: setupSteps.length })}
				<span class="lg:hidden">· {t(step.label)}</span>
			</p>
			<div class="h-1 overflow-hidden rounded-full bg-surface-sunken lg:hidden" aria-hidden="true">
				<div
					class="h-full bg-accent"
					style:width="{((index + 1) / setupSteps.length) * 100}%"
				></div>
			</div>
			<h2 id="setup-step" bind:this={heading} tabindex="-1" class="text-xl font-semibold">
				{t(step.title)}
			</h2>
			<p class="max-w-2xl text-fg-muted">{t(step.text)}</p>
		</div>

		{#if step.id === 'welcome'}
			<Card title={t('setup.welcome.need')}>
				<ul class="grid list-disc gap-1.5 ps-5 text-sm">
					<li>{t('setup.welcome.address')}</li>
					<li>{t('setup.welcome.apiKey')}</li>
					<li>{t('setup.welcome.hermes')}</li>
				</ul>
			</Card>
			<Card title={t('setup.welcome.safe')}>
				<p class="text-sm">{t('setup.welcome.safe.text')}</p>
				<p class="text-sm text-fg-muted">{t('setup.welcome.later')}</p>
			</Card>
		{:else if step.kinds}
			{#if error}
				<div
					class="grid justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
					role="alert"
				>
					<p class="text-danger">
						{error.status === null ? t('error.network') : t('error.http', { status: error.status })}
					</p>
					<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
				</div>
			{:else if !loaded}
				<p class="text-fg-muted">{t('common.loading')}</p>
			{:else}
				{#each infos as info (info.kind)}
					{@const connection = byKind.get(info.kind) ?? null}
					{#if connection}
						<ConnectionCard
							{info}
							{connection}
							webhookOpen={info.webhooks}
							bind:webhookAddress={address}
							onedit={() => (editing = info.kind)}
							onchanged={(next) => changed(info.kind, next)}
						/>
					{:else}
						<Card title={info.label} text={t(kindTexts[info.kind].purpose)}>
							<ConnectionForm
								{info}
								connection={null}
								inline
								onsaved={(saved) => changed(saved.kind, saved)}
							/>
						</Card>
					{/if}
				{/each}
				{#if step.id === 'jellyfin' && byKind.has('jellyfin')}
					<JellyfinPlugin />
				{/if}
			{/if}
		{:else if step.id === 'hermes'}
			<HermesStep part="access" />
		{:else if step.id === 'skill'}
			<SkillStep />
		{:else if step.id === 'reports'}
			<HermesStep part="reports" />
		{:else if step.id === 'done'}
			<DoneStep {kinds} {connections} />
		{/if}

		<footer class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
			{#if index > 0}
				<button type="button" onclick={() => go(index - 1)} class={button.secondary}>
					{t('setup.back')}
				</button>
			{/if}
			<span class="flex-1"></span>
			{#if last}
				<button type="button" onclick={leave} class={button.primary}>{t('setup.finish')}</button>
			{:else}
				<button
					type="button"
					onclick={() => go(index + 1)}
					class={untouched ? button.secondary : button.primary}
				>
					{index === 0 ? t('setup.start') : untouched ? t('setup.skip') : t('setup.next')}
				</button>
			{/if}
		</footer>
	</section>
</div>

{#if editingInfo}
	<ConnectionDialog
		info={editingInfo}
		connection={byKind.get(editingInfo.kind) ?? null}
		onsaved={(saved) => changed(saved.kind, saved)}
		onclose={() => (editing = null)}
	/>
{/if}
