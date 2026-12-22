<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import {
		createConnection,
		testConnection,
		testDraft,
		updateConnection,
		type Connection,
		type ConnectionKindInfo,
		type ConnectionTest
	} from '#lib/api/connections.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { fieldErrors } from '#lib/api/settings.ts';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SecretField from '#lib/settings/SecretField.svelte';
	import TestResult from '#lib/settings/TestResult.svelte';
	import {
		changesOf,
		draftOf,
		formErrors,
		formFieldOf,
		formOf,
		type ConnectionForm
	} from './form.ts';
	import { hasCategories, kindTexts } from './kinds.ts';

	/**
	 * Sets up or changes the connection of one service. "Verbindung testen" tries the values in
	 * the form, saved or not; a credential left empty is the stored one. In a dialog on the page
	 * "Verbindungen" (`ConnectionDialog`), in the page itself in the setup assistant.
	 */
	let {
		info,
		connection,
		onsaved,
		oncancel,
		titleId,
		inline = false
	}: {
		info: ConnectionKindInfo;
		/** `null`: a new connection. */
		connection: Connection | null;
		onsaved: (saved: Connection) => void;
		/** Left out: no button "Abbrechen". */
		oncancel?: () => void;
		/** Id for the heading of the form, which a dialog names itself after. */
		titleId?: string;
		/** Part of a page: no heading of its own, and the form grows instead of scrolling. */
		inline?: boolean;
	} = $props();

	// The form starts from the connection as it was when the dialog opened.
	// svelte-ignore state_referenced_locally
	let form = $state<ConnectionForm>(formOf(connection));
	let errors = $state<Record<string, string>>({});
	let problem = $state('');
	let saving = $state(false);
	let testing = $state(false);
	let tested = $state<ConnectionTest | null>(null);

	const id = $props.id();
	const name = $derived(connection?.name ?? info.label);
	const login = $derived(info.authentication === 'api_key_or_login');
	const categories = $derived(hasCategories(info));
	const example = $derived(`http://${info.kind}:${info.default_port}`);

	function clear(field: string): void {
		if (!(field in errors)) return;
		const rest = { ...errors };
		delete rest[field];
		errors = rest;
		if (Object.keys(rest).length === 0) problem = '';
	}

	/** Shows what the browser can check; true when the form may be sent. */
	function checkLocally(): boolean {
		const found = formErrors(info, form, connection);
		errors = Object.fromEntries(
			Object.entries(found).map(([field, text]) => [field, t(text.key, text.params)])
		);
		problem = Object.keys(errors).length > 0 ? t('settings.invalid') : '';
		return problem === '';
	}

	function refused(cause: unknown): void {
		const found: Record<string, string> = {};
		for (const [field, message] of Object.entries(fieldErrors(cause))) {
			const key = formFieldOf(field);
			if (!(key in found)) found[key] = message.replace(/^Value error, /, '');
		}
		errors = found;
		if (cause instanceof ApiError && cause.status === 409) problem = t('connections.exists');
		else if (cause instanceof ApiError && cause.status === 422) problem = t('settings.invalid');
		else if (cause instanceof ApiError && cause.status === null) problem = t('error.network');
		else {
			const said = problemOf(cause);
			problem = said.message ?? t('error.http', { status: said.status ?? 0 });
		}
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (saving || !checkLocally()) return;
		saving = true;
		try {
			const values = $state.snapshot(form);
			if (connection) {
				const changes = changesOf(info, connection, values);
				onsaved(
					Object.keys(changes).length > 0
						? await updateConnection(connection.id, changes)
						: connection
				);
			} else {
				onsaved(await createConnection(draftOf(info, values)));
			}
		} catch (cause) {
			refused(cause);
		} finally {
			saving = false;
		}
	}

	async function runTest(): Promise<void> {
		if (testing) return;
		tested = null;
		if (!checkLocally()) return;
		testing = true;
		try {
			const values = $state.snapshot(form);
			tested = connection
				? await testConnection(connection.id, changesOf(info, connection, values))
				: await testDraft(draftOf(info, values));
		} catch (cause) {
			refused(cause);
		} finally {
			testing = false;
		}
	}
</script>

{#snippet hint(field: string, help?: string)}
	{#if errors[field] || help}
		<div id={`${id}-${field}-hint`} class="grid gap-0.5 text-sm">
			{#if errors[field]}<p class="text-danger">{errors[field]}</p>{/if}
			{#if help}<p class="text-fg-muted">{help}</p>{/if}
		</div>
	{/if}
{/snippet}

{#snippet textField(
	field: 'name' | 'base_url' | 'public_url' | 'username',
	label: string,
	help?: string,
	placeholder?: string
)}
	<div class="grid gap-1">
		<label for={`${id}-${field}`} class="text-sm font-medium">{label}</label>
		<input
			id={`${id}-${field}`}
			type={field.endsWith('url') ? 'url' : 'text'}
			bind:value={form[field]}
			oninput={() => clear(field)}
			{placeholder}
			spellcheck="false"
			autocomplete="off"
			autocapitalize="none"
			aria-describedby={errors[field] || help ? `${id}-${field}-hint` : undefined}
			aria-invalid={errors[field] ? 'true' : undefined}
			class={[input, 'min-w-0', errors[field] && 'border-danger']}
		/>
		{@render hint(field, help)}
	</div>
{/snippet}

<form
	novalidate
	onsubmit={save}
	class={inline ? 'grid gap-4' : 'grid max-h-[90dvh] grid-rows-[auto_minmax(0,1fr)_auto]'}
>
	{#if !inline}
		<header class="border-b border-border px-4 py-3">
			<h2 id={titleId} class="font-semibold">
				{connection
					? t('connections.dialog.edit', { name })
					: t('connections.dialog.new', { name })}
			</h2>
			<p class="mt-0.5 text-sm text-fg-muted">{t(kindTexts[info.kind].purpose)}</p>
		</header>
	{/if}

	<div
		class={[
			'grid grid-cols-[minmax(0,1fr)] content-start gap-4',
			!inline && 'overflow-y-auto px-4 py-4'
		]}
	>
		{@render textField(
			'base_url',
			t('connections.field.baseUrl'),
			t('connections.field.baseUrl.hint', { example }),
			example
		)}

		<SecretField
			id={`${id}-api_key`}
			label={t('connections.field.apiKey')}
			help={t(kindTexts[info.kind].apiKey)}
			isSet={connection?.api_key_set ?? false}
			bind:value={form.api_key}
			bind:removed={form.api_key_removed}
			error={errors.api_key}
		/>

		{#if login}
			{@render textField('username', t('connections.field.username'))}
			<SecretField
				id={`${id}-password`}
				label={t('connections.field.password')}
				help={t('connections.field.login.hint')}
				isSet={connection?.password_set ?? false}
				bind:value={form.password}
				bind:removed={form.password_removed}
				error={errors.password}
			/>
		{/if}

		{#if categories}
			<div class="grid gap-1">
				<label for={`${id}-categories`} class="text-sm font-medium">
					{t('connections.field.categories')}
				</label>
				<input
					id={`${id}-categories`}
					type="text"
					bind:value={form.categories}
					oninput={() => clear('categories')}
					placeholder="movies, tv"
					spellcheck="false"
					autocomplete="off"
					autocapitalize="none"
					aria-describedby={`${id}-categories-hint`}
					aria-invalid={errors.categories ? 'true' : undefined}
					class={[input, 'min-w-0', errors.categories && 'border-danger']}
				/>
				{@render hint('categories', t('connections.field.categories.hint'))}
			</div>
		{/if}

		{@render textField(
			'name',
			t('connections.field.name'),
			t('connections.field.name.hint', { label: info.label }),
			info.label
		)}

		{@render textField(
			'public_url',
			t('connections.field.publicUrl'),
			t('connections.field.publicUrl.hint')
		)}

		{#if tested?.state === 'no_adapter'}
			<p class="rounded-md border border-border px-3 py-2 text-sm text-fg-muted" role="status">
				{t('connections.test.noAdapter', { name })}
			</p>
		{:else if tested}
			<TestResult status={tested} />
		{/if}
	</div>

	<footer
		class={[
			'flex flex-wrap items-center gap-2',
			inline ? 'border-t border-border pt-4' : 'border-t border-border px-4 py-3'
		]}
	>
		<button type="submit" disabled={saving} class={button.primary}>
			{saving ? t('settings.saving') : connection ? t('settings.save') : t('connections.create')}
		</button>
		<button
			type="button"
			onclick={runTest}
			disabled={testing}
			title={t('settings.test.hint')}
			class={button.secondary}
		>
			{testing ? t('settings.testing') : t('settings.test')}
		</button>
		{#if oncancel}
			<button type="button" onclick={oncancel} class={button.quiet}>
				{t('connections.cancel')}
			</button>
		{/if}
		{#if problem}
			<p class="text-sm text-danger" role="alert">{problem}</p>
		{/if}
	</footer>
</form>
