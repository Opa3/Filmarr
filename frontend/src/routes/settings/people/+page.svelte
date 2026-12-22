<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import {
		changePerson,
		createPerson,
		deletePerson,
		getPeople,
		refs,
		type HermesAccess,
		type PeoplePage,
		type Person,
		type PersonAccount,
		type Suggestion
	} from '#lib/api/people.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import AccountChip from '#lib/people/AccountChip.svelte';
	import PersonEditor from '#lib/people/PersonEditor.svelte';
	import { describeSaveProblem, sortAccounts } from '#lib/people/accounts.ts';
	import Users from '@lucide/svelte/icons/users';
	import { onMount, tick } from 'svelte';

	let page = $state<PeoplePage | null>(null);
	let error = $state<ApiError | null>(null);
	/** The open form: a person to change, or `null` for a new one, with what it starts with. */
	type Draft = { name: string; accounts: PersonAccount[]; hermes?: HermesAccess };
	let editing = $state<{ person: Person | null; draft: Draft } | null>(null);
	let confirmDelete = $state<number | null>(null);
	let busy = $state(false);
	let problem = $state('');

	async function load(): Promise<void> {
		error = null;
		try {
			page = await getPeople();
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	onMount(load);

	/** Hermes tells people apart, but nobody with a name in the chat may do everything. */
	const nobodyInCharge = $derived(
		page !== null &&
			page.hermes_people &&
			!page.people.some(
				(person) =>
					person.hermes === 'admin' && person.accounts.some((account) => account.kind === 'chat')
			)
	);

	async function open(person: Person | null, draft: Draft) {
		problem = '';
		editing = {
			person,
			draft: { name: draft.name, accounts: sortAccounts(draft.accounts), hermes: draft.hermes }
		};
		await tick();
		document.getElementById('person-editor')?.scrollIntoView({ block: 'nearest' });
	}

	function personOf(id: number | null): Person | null {
		return id === null ? null : (page?.people.find((item) => item.id === id) ?? null);
	}

	/** A suggestion with the accounts the person has already, as the form starts with it. */
	function adjust(suggestion: Suggestion): void {
		const person = personOf(suggestion.person_id);
		void open(person, {
			name: person?.name ?? suggestion.name,
			accounts: [...(person?.accounts ?? []), ...suggestion.accounts],
			hermes: person?.hermes
		});
	}

	async function accept(suggestion: Suggestion): Promise<void> {
		if (busy || !page) return;
		busy = true;
		problem = '';
		try {
			const person = personOf(suggestion.person_id);
			if (person === null) {
				await createPerson(suggestion.name, refs(suggestion.accounts));
			} else {
				await changePerson(person.id, {
					accounts: refs([...person.accounts, ...suggestion.accounts])
				});
			}
			await load();
		} catch (cause) {
			problem = describeSaveProblem(cause, page.accounts);
		} finally {
			busy = false;
		}
	}

	async function remove(person: Person): Promise<void> {
		if (busy) return;
		busy = true;
		problem = '';
		try {
			await deletePerson(person.id);
			confirmDelete = null;
			if (editing?.person?.id === person.id) editing = null;
			await load();
		} catch (cause) {
			problem = describeSaveProblem(cause, page?.accounts ?? []);
		} finally {
			busy = false;
		}
	}

	async function saved(): Promise<void> {
		editing = null;
		await load();
	}
</script>

{#if error}
	<div
		class="grid justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
		role="alert"
	>
		<p class="text-danger">{t('people.error')}</p>
		<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
	</div>
{:else if !page}
	<p class="text-fg-muted">{t('common.loading')}</p>
{:else}
	<div class="grid grid-cols-[minmax(0,1fr)] gap-6">
		<p class="max-w-3xl text-sm text-fg-muted">{t('people.intro')}</p>

		{#if nobodyInCharge}
			<p class="max-w-3xl text-sm text-warn" role="status">{t('people.hermes.noAdmin')}</p>
		{/if}

		{#if problem}
			<p class="text-sm text-danger" role="alert">{problem}</p>
		{/if}

		{#if editing}
			{#key editing}
				<PersonEditor
					{page}
					person={editing.person}
					draft={editing.draft}
					onsaved={saved}
					oncancel={() => (editing = null)}
				/>
			{/key}
		{/if}

		{#if page.suggestions.length > 0}
			<Card title={t('people.suggestions.title')} text={t('people.suggestions.text')} flush>
				<ul class="divide-y divide-border">
					{#each page.suggestions as suggestion, index (index)}
						<li class="grid gap-2 px-4 py-3">
							<div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
								<p class="min-w-0">
									<span class="font-semibold">{suggestion.name}</span>
									<span class="text-sm text-fg-muted">
										·
										{suggestion.person_id === null
											? t('people.suggestion.new')
											: t('people.suggestion.add', { name: suggestion.name })}
									</span>
								</p>
								<div class="flex flex-wrap gap-2">
									<button
										type="button"
										onclick={() => accept(suggestion)}
										disabled={busy}
										class={button.smallSecondary}
									>
										{t('people.suggestion.accept')}
									</button>
									<button
										type="button"
										onclick={() => adjust(suggestion)}
										class={button.smallQuiet}
									>
										{t('people.suggestion.adjust')}
									</button>
								</div>
							</div>
							<ul class="flex flex-wrap gap-2">
								{#each suggestion.accounts as account (`${account.kind}:${account.key}`)}
									<li class="max-w-full min-w-0"><AccountChip {account} /></li>
								{/each}
							</ul>
							<p class="text-xs text-fg-muted">
								{suggestion.reasons
									.map((reason) => t(`people.suggestion.reason.${reason}`))
									.join(' · ')}
							</p>
						</li>
					{/each}
				</ul>
			</Card>
		{/if}

		<Card id="people-list" title={t('people.list.title')} text={t('people.list.text')} flush>
			{#snippet actions()}
				<button
					type="button"
					onclick={() => open(null, { name: '', accounts: [] })}
					class={button.secondary}
				>
					{t('people.list.add')}
				</button>
			{/snippet}
			{#if page.people.length === 0}
				<div class="p-4">
					<EmptyState
						icon={Users}
						title={t('people.list.empty.title')}
						text={t('people.list.empty.text')}
					/>
				</div>
			{:else}
				<ul class="divide-y divide-border">
					{#each page.people as person (person.id)}
						<li class="grid gap-2 px-4 py-3">
							<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
								<p class="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
									<span class="min-w-0 truncate font-semibold">{person.name}</span>
									{#if person.hermes !== 'none'}
										<span
											class="rounded-full border border-border px-2 py-0.5 text-xs text-fg-muted"
											>{t(`people.hermes.badge.${person.hermes}`)}</span
										>
									{/if}
								</p>
								<div class="flex flex-wrap gap-2">
									<button
										type="button"
										onclick={() => open(person, person)}
										class={button.smallSecondary}
									>
										{t('people.edit')}
									</button>
									{#if confirmDelete === person.id}
										<button
											type="button"
											onclick={() => remove(person)}
											disabled={busy}
											class={button.smallDanger}
										>
											{t('people.deleteConfirm')}
										</button>
										<button
											type="button"
											onclick={() => (confirmDelete = null)}
											class={button.smallQuiet}
										>
											{t('people.keep')}
										</button>
									{:else}
										<button
											type="button"
											onclick={() => (confirmDelete = person.id)}
											class={button.smallWarn}
										>
											{t('people.delete')}
										</button>
									{/if}
								</div>
							</div>
							{#if person.accounts.length === 0}
								<p class="text-sm text-fg-muted">{t('people.list.noAccounts')}</p>
							{:else}
								<ul class="flex flex-wrap gap-2">
									{#each sortAccounts(person.accounts) as account (`${account.kind}:${account.key}`)}
										<li class="max-w-full min-w-0"><AccountChip {account} /></li>
									{/each}
								</ul>
							{/if}
							{#if confirmDelete === person.id}
								<p class="text-sm text-fg-muted">{t('people.deleteHint')}</p>
							{/if}
						</li>
					{/each}
				</ul>
			{/if}
		</Card>
	</div>
{/if}
