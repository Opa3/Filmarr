<script lang="ts">
	import { saveRoleMappings, type Role, type RoleMapping, type RoleSource } from '#lib/api/auth.ts';
	import { ApiError } from '#lib/api/client.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import Card from '#lib/components/Card.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.ts';
	import { Plus, X } from '@lucide/svelte';
	import { authProblem } from './errors.ts';
	import { rowErrors, sameMappings, toMappings, type MappingRow } from './mappings.ts';

	/**
	 * "Wer darf herein?": which groups or roles of Keycloak make an admin or a reader of Filmarr
	 * (docs/anmeldung.md, docs/personen.md#leser). Without a row nobody gets in via Keycloak.
	 * `mappings` is what is saved; it changes with a save.
	 */
	let { mappings = $bindable() }: { mappings: RoleMapping[] } = $props();

	const sources: readonly { value: RoleSource; label: MessageKey }[] = [
		{ value: 'group', label: 'security.roles.source.group' },
		{ value: 'role', label: 'security.roles.source.role' }
	];
	const roles: readonly { value: Role; label: MessageKey }[] = [
		{ value: 'admin', label: 'security.roles.role.admin' },
		{ value: 'reader', label: 'security.roles.role.reader' }
	];

	/** A row of the form. `id` keeps its inputs in place while rows come and go. */
	type Row = MappingRow & { id: number };
	let nextId = 0;
	let rows = $state<Row[]>([]);
	let errors = $state<(MessageKey | null)[]>([]);
	let problem = $state('');
	let saving = $state(false);
	let justSaved = $state(false);

	function reset(): void {
		rows = mappings.map(({ source, value, role }) => ({ id: nextId++, source, value, role }));
		errors = [];
		problem = '';
	}
	reset();

	const dirty = $derived(!sameMappings(rows, mappings));

	function add(): void {
		rows.push({ id: nextId++, source: 'group', value: '', role: 'admin' });
		errors = [];
		justSaved = false;
	}

	function remove(index: number): void {
		rows.splice(index, 1);
		errors = [];
		justSaved = false;
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (!dirty || saving) return;
		justSaved = false;
		errors = rowErrors(rows);
		if (errors.some(Boolean)) {
			problem = t('settings.invalid');
			return;
		}
		saving = true;
		try {
			mappings = await saveRoleMappings(toMappings(rows));
			reset();
			justSaved = true;
		} catch (cause) {
			if (cause instanceof ApiError && cause.status === 422) {
				problem = problemOf(cause).message ?? t('settings.invalid');
			} else {
				const text = authProblem(cause);
				problem = t(text.key, text.params);
			}
		} finally {
			saving = false;
		}
	}
</script>

<Card id="security-roles" title={t('security.roles.title')} text={t('security.roles.text')}>
	<form novalidate onsubmit={save} class="grid grid-cols-[minmax(0,1fr)] gap-4">
		<p class="text-sm text-fg-muted">{t('security.roles.help')}</p>

		{#if rows.length === 0}
			<p class="rounded-md border border-dashed border-border px-3 py-3 text-sm text-fg-muted">
				{t('security.roles.empty')}
			</p>
		{:else}
			<ul class="grid grid-cols-[minmax(0,1fr)] gap-3">
				{#each rows as row, index (row.id)}
					{@const error = errors[index]}
					<li class="grid grid-cols-[minmax(0,1fr)] gap-1">
						<div class="flex flex-wrap items-center gap-2">
							<select
								bind:value={row.source}
								aria-label={t('security.roles.source')}
								class={[input, 'w-full sm:w-44']}
							>
								{#each sources as source (source.value)}
									<option value={source.value}>{t(source.label)}</option>
								{/each}
							</select>
							<input
								type="text"
								bind:value={row.value}
								aria-label={t('security.roles.value')}
								placeholder={t('security.roles.value')}
								aria-invalid={error ? 'true' : undefined}
								spellcheck="false"
								autocomplete="off"
								autocapitalize="none"
								class={[input, 'min-w-0 flex-1', error && 'border-danger']}
							/>
							<select
								bind:value={row.role}
								aria-label={t('security.roles.role')}
								class={[input, 'w-full sm:w-32']}
							>
								{#each roles as role (role.value)}
									<option value={role.value}>{t(role.label)}</option>
								{/each}
							</select>
							<button
								type="button"
								onclick={() => remove(index)}
								aria-label={t('security.roles.remove')}
								title={t('security.roles.remove')}
								class="grid size-9 shrink-0 place-items-center rounded-md text-fg-muted hover:bg-surface-sunken hover:text-fg"
							>
								<X class="size-4" aria-hidden="true" />
							</button>
						</div>
						{#if error}
							<p class="text-sm text-danger">{t(error)}</p>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}

		<button
			type="button"
			onclick={add}
			class={[button.secondary, 'flex items-center gap-1.5 justify-self-start']}
		>
			<Plus class="size-4" aria-hidden="true" />
			{t('security.roles.add')}
		</button>

		<div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
			<button type="submit" disabled={!dirty || saving} class={button.primary}>
				{saving ? t('settings.saving') : t('settings.save')}
			</button>
			{#if dirty}
				<button type="button" onclick={reset} class={button.quiet}>{t('settings.discard')}</button>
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
</Card>
