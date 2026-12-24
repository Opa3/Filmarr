<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import type { ServiceStatus } from '#lib/api/services.ts';
	import {
		fieldErrors,
		getSection,
		updateSection,
		type SectionChanges
	} from '#lib/api/settings.ts';
	import Card from '#lib/components/Card.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { onMount, type Snippet } from 'svelte';
	import {
		asSaved,
		changesFrom,
		emptyState,
		errorFor,
		extraFields,
		initialState,
		isTextKind,
		isVisible,
		localErrors,
		standingErrors,
		valuesOf,
		type FieldDef,
		type FormState,
		type Saved,
		type SectionDef
	} from './form.ts';
	import SecretField from './SecretField.svelte';
	import TestResult from './TestResult.svelte';

	/**
	 * One section of the settings as a card with its form: loads the values, shows an input per
	 * field, saves only what changed, and offers "Verbindung testen" if the section has a test.
	 * A field the backend returns and the UI does not know yet gets an input by itself.
	 */
	let {
		def,
		initial,
		after,
		onsaved
	}: {
		def: SectionDef;
		/** Values the page has loaded already. Left out: the form loads them itself. */
		initial?: object;
		/** More below the fields, with the saved values and the state of the form at hand. */
		after?: Snippet<[Saved, FormState]>;
		/** Called with the section as it is after a save. */
		onsaved?: (saved: Saved) => void;
	} = $props();

	let saved = $state<Saved | null>(null);
	let form = $state<FormState>(emptyState());
	let loadError = $state<ApiError | null>(null);
	let errors = $state<Record<string, string>>({});
	/** The values of the fields when the errors came up: a changed field loses its error. */
	let errorValues = $state<Record<string, string>>({});
	let requestError = $state('');
	/** Whether `requestError` only sums up field errors: then it goes with the last of them. */
	let aboutFields = $state(false);
	let saving = $state(false);
	let justSaved = $state(false);
	let testing = $state(false);
	let tested = $state<ServiceStatus | null>(null);

	function allFields(section: Saved): FieldDef[] {
		return [...def.fields, ...extraFields(section, def.fields, def.ignore)];
	}

	const fields = $derived(saved ? allFields(saved) : []);
	const extras = $derived(fields.slice(def.fields.length));
	const changes = $derived(saved ? changesFrom(saved, form, fields) : {});
	const dirty = $derived(Object.keys(changes).length > 0);
	const shown = $derived(standingErrors(errors, errorValues, form));
	const problem = $derived(aboutFields && Object.keys(shown).length === 0 ? '' : requestError);

	function apply(section: Saved): void {
		saved = section;
		form = initialState(section, allFields(section));
		showErrors({}, '');
	}

	function showErrors(found: Record<string, string>, summary: string): void {
		errors = found;
		errorValues = valuesOf(form, fields);
		requestError = summary;
		aboutFields = Object.keys(found).length > 0;
	}

	async function load(): Promise<void> {
		loadError = null;
		try {
			apply(asSaved(await (def.load ? def.load() : getSection(def.section))));
		} catch (cause) {
			loadError = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	onMount(() => {
		if (initial) apply(asSaved(initial));
		else void load();
	});

	function describe(cause: unknown): string {
		if (cause instanceof ApiError && cause.status !== null) {
			return cause.status === 422
				? t('settings.invalid')
				: t('error.http', { status: cause.status });
		}
		return t('error.network');
	}

	function refused(cause: unknown): void {
		showErrors(def.errorsOf ? def.errorsOf(cause) : fieldErrors(cause), describe(cause));
	}

	/** Plain copy of the changes, for sending (the form state is a reactive proxy). */
	function currentChanges(): SectionChanges {
		return $state.snapshot(changes) as SectionChanges;
	}

	/** Shows the checks the browser can do; true when the form may be sent. */
	function checkLocally(): boolean {
		const found = localErrors(form, fields, saved ?? {});
		const ok = Object.keys(found).length === 0;
		showErrors(
			Object.fromEntries(
				Object.entries(found).map(([name, error]) => [name, t(error.key, error.params)])
			),
			ok ? '' : t('settings.invalid')
		);
		return ok;
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (!dirty || saving || !checkLocally()) return;
		saving = true;
		justSaved = false;
		try {
			const sent = currentChanges();
			apply(asSaved(await (def.save ? def.save(sent) : updateSection(def.section, sent))));
			justSaved = true;
			tested = null;
			if (saved) onsaved?.(saved);
		} catch (cause) {
			refused(cause);
		} finally {
			saving = false;
		}
	}

	async function runTest(): Promise<void> {
		if (!def.test || testing) return;
		tested = null;
		if (!checkLocally()) return;
		testing = true;
		try {
			tested = await def.test(currentChanges());
		} catch (cause) {
			refused(cause);
		} finally {
			testing = false;
		}
	}

	function discard(): void {
		if (saved) apply(saved);
		tested = null;
	}

	function labelOf(field: FieldDef): string {
		return field.label ? t(field.label) : field.name;
	}

	function fieldId(field: FieldDef): string {
		return `${def.section}-${field.name}`;
	}
</script>

{#snippet hint(field: FieldDef)}
	{@const error = errorFor(shown, field.name)}
	{#if error || field.help}
		<div id={`${fieldId(field)}-hint`} class="grid gap-0.5 text-sm">
			{#if error}
				<p class="text-danger">{error}</p>
			{/if}
			{#if field.help}
				<p class="text-fg-muted">{t(field.help)}</p>
			{/if}
		</div>
	{/if}
{/snippet}

{#snippet control(field: FieldDef)}
	{@const id = fieldId(field)}
	{@const error = errorFor(shown, field.name)}
	{@const described = error || field.help ? `${id}-hint` : undefined}
	{#if field.kind === 'secret'}
		<SecretField
			{id}
			label={labelOf(field)}
			help={field.help ? t(field.help) : undefined}
			isSet={saved?.[`${field.name}_set`] === true}
			bind:value={form.secrets[field.name]}
			bind:removed={form.removed[field.name]}
			{error}
		/>
	{:else if field.kind === 'number'}
		<div class="grid content-start gap-1">
			<label for={id} class="text-sm font-medium">{labelOf(field)}</label>
			<input
				{id}
				type="number"
				bind:value={form.numbers[field.name]}
				min={field.min}
				max={field.max}
				step={field.step ?? 1}
				placeholder={field.nullable ? t('settings.noLimit') : undefined}
				aria-describedby={described}
				aria-invalid={error ? 'true' : undefined}
				class={[input, 'max-w-48', error && 'border-danger']}
			/>
			{@render hint(field)}
		</div>
	{:else if field.kind === 'toggle'}
		<div class="grid gap-1">
			<label class="flex items-center gap-2 text-sm font-medium">
				<input
					{id}
					type="checkbox"
					bind:checked={form.flags[field.name]}
					aria-describedby={described}
				/>
				{labelOf(field)}
			</label>
			{@render hint(field)}
		</div>
	{:else if field.kind === 'heading'}
		<h3 class="border-t border-border pt-3 text-sm font-semibold">{labelOf(field)}</h3>
	{:else if field.kind === 'select'}
		<div class="grid gap-1">
			<label for={id} class="text-sm font-medium">{labelOf(field)}</label>
			<select
				{id}
				bind:value={form.text[field.name]}
				aria-describedby={described}
				aria-invalid={error ? 'true' : undefined}
				class={[input, error && 'border-danger']}
			>
				{#each field.options ?? [] as option (option.value)}
					<option value={option.value}>{t(option.label)}</option>
				{/each}
			</select>
			{@render hint(field)}
		</div>
	{:else if isTextKind(field.kind)}
		<div class="grid gap-1">
			<label for={id} class="text-sm font-medium">{labelOf(field)}</label>
			<input
				{id}
				type={field.kind === 'url' ? 'url' : 'text'}
				bind:value={form.text[field.name]}
				placeholder={field.placeholder}
				spellcheck="false"
				autocomplete="off"
				autocapitalize="none"
				aria-describedby={described}
				aria-invalid={error ? 'true' : undefined}
				class={[input, 'min-w-0', error && 'border-danger']}
			/>
			{@render hint(field)}
		</div>
	{/if}
{/snippet}

<Card
	id={`${def.section}-title`}
	title={t(def.title)}
	text={def.description ? t(def.description) : undefined}
>
	{#if loadError}
		<div class="grid justify-items-start gap-3 py-2" role="alert">
			<p class="text-danger">
				{loadError.status === null
					? t('error.network')
					: t('error.http', { status: loadError.status })}
			</p>
			<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
		</div>
	{:else if !saved}
		<p class="py-2 text-fg-muted">{t('common.loading')}</p>
	{:else}
		<form novalidate onsubmit={save} class="grid grid-cols-[minmax(0,1fr)] gap-4">
			{#each def.fields as field (field.name)}
				{#if isVisible(field, form)}
					{@render control(field)}
				{/if}
			{/each}

			{#if extras.length > 0}
				<div class="grid grid-cols-[minmax(0,1fr)] gap-4 border-t border-border pt-4">
					<p class="text-sm text-fg-muted">{t('settings.more')}</p>
					{#each extras as field (field.name)}
						{@render control(field)}
					{/each}
				</div>
			{/if}

			{#if after}
				{@render after(saved, form)}
			{/if}

			{#if tested}
				<TestResult status={tested} />
			{/if}

			<div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
				<button type="submit" disabled={!dirty || saving} class={button.primary}>
					{saving ? t('settings.saving') : t('settings.save')}
				</button>
				{#if def.test}
					<button
						type="button"
						onclick={runTest}
						disabled={testing}
						title={t('settings.test.hint')}
						class={button.secondary}
					>
						{testing ? t('settings.testing') : t(def.testLabel ?? 'settings.test')}
					</button>
				{/if}
				{#if dirty}
					<button type="button" onclick={discard} class={button.quiet}>
						{t('settings.discard')}
					</button>
				{/if}
				<p class="text-sm" aria-live="polite">
					{#if problem}
						<span class="text-danger">{problem}</span>
					{:else if dirty}
						<span class="text-warn">{t('settings.unsaved')}</span>
					{:else if justSaved}
						<span class="text-ok">{t('settings.saved')}</span>
					{/if}
				</p>
			</div>
		</form>
	{/if}
</Card>
