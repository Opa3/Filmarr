<script lang="ts">
	import {
		changePerson,
		createPerson,
		refs,
		type HermesAccess,
		type PeoplePage,
		type Person,
		type PersonAccount
	} from '#lib/api/people.ts';
	import Card from '#lib/components/Card.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import AccountChip from './AccountChip.svelte';
	import {
		KINDS,
		chatAccount,
		chatName,
		describeSaveProblem,
		sameAccount,
		sortAccounts
	} from './accounts.ts';

	/**
	 * A person to make or to change: the name, the accounts as tags to take away, a list of the
	 * known accounts to add one, a field for names in the chat and what the person may do
	 * through Hermes. Saved as one, so a suggestion can be adjusted before it becomes a person.
	 */
	let {
		page,
		person,
		draft,
		onsaved,
		oncancel
	}: {
		page: PeoplePage;
		/** The person to change; `null`: a new one. */
		person: Person | null;
		/** What the form starts with: the person, or a suggestion. */
		draft: { name: string; accounts: PersonAccount[]; hermes?: HermesAccess };
		onsaved: (saved: Person) => void;
		oncancel: () => void;
	} = $props();

	// The form keeps its own copy of what it started with: changes stay here until saved.
	// svelte-ignore state_referenced_locally
	let name = $state(draft.name);
	// svelte-ignore state_referenced_locally
	let accounts = $state<PersonAccount[]>([...draft.accounts]);
	// svelte-ignore state_referenced_locally
	let hermes = $state<HermesAccess>(draft.hermes ?? 'none');
	const ACCESS: HermesAccess[] = ['none', 'request', 'admin'];
	let picked = $state('');
	let chat = $state('');
	let saving = $state(false);
	let problem = $state('');

	const owners = $derived(new Map(page.people.map((item) => [item.id, item.name])));
	const choices = $derived(
		KINDS.filter((kind) => kind !== 'chat').map((kind) => ({
			kind,
			accounts: sortAccounts(page.accounts.filter((item) => item.kind === kind))
		}))
	);
	const chatValid = $derived(chatName(chat) !== null);

	function optionValue(account: Pick<PersonAccount, 'kind' | 'key'>): string {
		return `${account.kind}:${account.key}`;
	}

	function takenBy(account: PersonAccount): string | null {
		if (account.person_id === null || account.person_id === person?.id) return null;
		return owners.get(account.person_id) ?? null;
	}

	function add(event: Event): void {
		const value = (event.currentTarget as HTMLSelectElement).value;
		const found = page.accounts.find((item) => optionValue(item) === value);
		if (found && !accounts.some((item) => sameAccount(item, found))) {
			accounts = sortAccounts([...accounts, found]);
		}
		picked = '';
	}

	function addChat(): void {
		const value = chatName(chat);
		if (value === null) return;
		if (!accounts.some((item) => sameAccount(item, { kind: 'chat', key: value }))) {
			accounts = sortAccounts([...accounts, chatAccount(value)]);
		}
		chat = '';
	}

	function remove(account: PersonAccount): void {
		accounts = accounts.filter((item) => !sameAccount(item, account));
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (saving || !name.trim()) return;
		saving = true;
		problem = '';
		try {
			const saved =
				person === null
					? await createPerson(name.trim(), refs(accounts), hermes)
					: await changePerson(person.id, {
							name: name.trim(),
							hermes,
							accounts: refs(accounts)
						});
			onsaved(saved);
		} catch (cause) {
			problem = describeSaveProblem(cause, page.accounts);
		} finally {
			saving = false;
		}
	}
</script>

<Card
	id="person-editor"
	title={person === null ? t('people.editor.new') : t('people.editor.edit', { name: person.name })}
	text={t('people.editor.text')}
>
	<form onsubmit={save} class="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-5">
		<label class="grid max-w-md gap-1">
			<span class="text-sm font-medium">{t('people.editor.name')}</span>
			<input bind:value={name} required maxlength="255" class={input} autocomplete="off" />
		</label>

		<div class="grid gap-2">
			<span class="text-sm font-medium">{t('people.editor.accounts')}</span>
			{#if accounts.length === 0}
				<p class="text-sm text-fg-muted">{t('people.editor.none')}</p>
			{:else}
				<ul class="flex flex-wrap gap-2">
					{#each accounts as account (optionValue(account))}
						<li class="max-w-full min-w-0">
							<AccountChip {account} onremove={() => remove(account)} />
						</li>
					{/each}
				</ul>
			{/if}
		</div>

		<label class="grid max-w-md gap-1">
			<span class="text-sm font-medium">{t('people.editor.add')}</span>
			<select bind:value={picked} onchange={add} class={input}>
				<option value="">{t('people.editor.choose')}</option>
				{#each choices as group (group.kind)}
					{#if group.accounts.length > 0}
						<optgroup label={t(`people.kind.${group.kind}`)}>
							{#each group.accounts as account (optionValue(account))}
								{@const owner = takenBy(account)}
								<option
									value={optionValue(account)}
									disabled={owner !== null || accounts.some((item) => sameAccount(item, account))}
								>
									{owner === null
										? account.label
										: t('people.editor.taken', { account: account.label, person: owner })}
								</option>
							{/each}
						</optgroup>
					{/if}
				{/each}
			</select>
			{#if page.seerr.state === 'no_connection'}
				<span class="text-sm text-fg-muted">{t('people.editor.seerrMissing')}</span>
			{:else if page.seerr.state === 'error'}
				<span class="text-sm text-warn"
					>{t('people.editor.seerrError', { message: page.seerr.message })}</span
				>
			{/if}
		</label>

		<div class="grid max-w-md gap-1">
			<label for="person-chat" class="text-sm font-medium">{t('people.editor.chat')}</label>
			<div class="flex gap-2">
				<input
					id="person-chat"
					bind:value={chat}
					class={[input, 'min-w-0 flex-1']}
					placeholder="@anna:example.org"
					autocomplete="off"
					aria-describedby="person-chat-hint"
					onkeydown={(event) => {
						if (event.key === 'Enter') {
							event.preventDefault();
							addChat();
						}
					}}
				/>
				<button type="button" onclick={addChat} disabled={!chatValid} class={button.secondary}>
					{t('people.editor.chat.add')}
				</button>
			</div>
			<span id="person-chat-hint" class="text-sm text-fg-muted">{t('people.editor.chat.hint')}</span
			>
		</div>

		<label class="grid max-w-md gap-1">
			<span class="text-sm font-medium">{t('people.editor.hermes')}</span>
			<select bind:value={hermes} class={input} aria-describedby="person-hermes-hint">
				{#each ACCESS as access (access)}
					<option value={access}>{t(`people.hermes.${access}`)}</option>
				{/each}
			</select>
			<span id="person-hermes-hint" class="text-sm text-fg-muted">
				{t(`people.hermes.${hermes}.hint`)}
				{#if !page.hermes_people}{t('people.hermes.off')}{/if}
			</span>
		</label>

		<div class="flex flex-wrap items-center gap-3">
			<button type="submit" disabled={saving || !name.trim()} class={button.primary}>
				{saving ? t('people.editor.saving') : t('people.editor.save')}
			</button>
			<button type="button" onclick={oncancel} class={button.quiet}>
				{t('people.editor.cancel')}
			</button>
			{#if problem}
				<span class="text-sm text-danger" role="alert">{problem}</span>
			{/if}
		</div>
	</form>
</Card>
