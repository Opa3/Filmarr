import { testAi, type AiSettings } from '#lib/api/ai.ts';
import { fieldErrors, getSection, updateSection, type SectionChanges } from '#lib/api/settings.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { FieldDef, SectionDef } from '#lib/settings/form.ts';

/**
 * Section "ai" as a form (settings tab "KI"): the provider, the fallbacks, one key and model per
 * provider, and the limits. The values are the backend's (core/settings/sections/ai.py).
 *
 * The form knows text, numbers and switches, not lists. So the fallback providers are spread
 * over three selects (`fallback_1` …), as the quality rules do with their languages; `toForm`
 * and `fromForm` convert between the API's shape and the form's.
 */

/** How many fallbacks the backend takes (`MAX_FALLBACKS`). */
export const SLOTS = 3;

/** The providers in the order of the select; `none` comes first for the main provider. */
export const providers = [
	{ value: 'ollama', label: 'ai.settings.providerOllama' },
	{ value: 'ollama_cloud', label: 'ai.settings.providerOllamaCloud' },
	{ value: 'anthropic', label: 'ai.settings.providerAnthropic' },
	{ value: 'gemini', label: 'ai.settings.providerGemini' },
	{ value: 'deepseek', label: 'ai.settings.providerDeepseek' },
	{ value: 'moonshot', label: 'ai.settings.providerMoonshot' },
	{ value: 'qwen', label: 'ai.settings.providerQwen' },
	{ value: 'zai', label: 'ai.settings.providerZai' },
	{ value: 'openrouter', label: 'ai.settings.providerOpenrouter' },
	{ value: 'groq', label: 'ai.settings.providerGroq' },
	{ value: 'mistral', label: 'ai.settings.providerMistral' },
	{ value: 'xai', label: 'ai.settings.providerXai' },
	{ value: 'openai', label: 'ai.settings.providerOpenai' },
	{ value: 'openai_compatible', label: 'ai.settings.providerOpenaiCompatible' }
] as const satisfies readonly { value: string; label: MessageKey }[];

type ProviderName = (typeof providers)[number]['value'];

/** The OpenAI-compatible providers: one key and one model each (backend `PRESETS`). */
const presets = [
	{ value: 'deepseek', help: 'ai.settings.deepseekApiKeyHelp', placeholder: 'deepseek-chat' },
	{
		value: 'moonshot',
		help: 'ai.settings.moonshotApiKeyHelp',
		placeholder: 'kimi-k2-turbo-preview'
	},
	{ value: 'qwen', help: 'ai.settings.qwenApiKeyHelp', placeholder: 'qwen-plus' },
	{ value: 'zai', help: 'ai.settings.zaiApiKeyHelp', placeholder: 'glm-4.6' },
	{
		value: 'openrouter',
		help: 'ai.settings.openrouterApiKeyHelp',
		placeholder: 'deepseek/deepseek-chat'
	},
	{ value: 'groq', help: 'ai.settings.groqApiKeyHelp', placeholder: 'llama-3.3-70b-versatile' },
	{ value: 'mistral', help: 'ai.settings.mistralApiKeyHelp', placeholder: 'mistral-small-latest' },
	{ value: 'xai', help: 'ai.settings.xaiApiKeyHelp', placeholder: 'grok-4-fast' },
	{ value: 'openai', help: 'ai.settings.openaiApiKeyHelp', placeholder: 'gpt-5-mini' }
] as const satisfies readonly { value: string; help: MessageKey; placeholder: string }[];

export function slotName(index: number): string {
	return `fallback_${index + 1}`;
}

const slotNames = Array.from({ length: SLOTS }, (_, index) => slotName(index));

/** The section as the form holds it: every value of the API but the list, plus the slots. */
export type FormValues = Record<string, unknown>;

export function toForm(settings: AiSettings): FormValues {
	const { fallback_providers, ...rest } = settings;
	const form: FormValues = { ...rest };
	slotNames.forEach((name, index) => (form[name] = fallback_providers[index] ?? ''));
	return form;
}

/**
 * The changes of the form as the API takes them. The list goes whole as soon as one slot
 * changed: the slots the form did not change come from `current`, the values as the form was
 * loaded or saved the last time. Empty slots drop out, so a gap closes.
 */
export function fromForm(changes: SectionChanges, current: FormValues): SectionChanges {
	const sent: SectionChanges = {};
	for (const [name, value] of Object.entries(changes)) {
		if (!slotNames.includes(name)) sent[name] = value;
	}
	if (slotNames.some((name) => name in changes)) {
		sent.fallback_providers = slotNames
			.map((name) => String(name in changes ? changes[name] : (current[name] ?? '')))
			.filter((value) => value !== '');
	}
	return sent;
}

/** The field errors of the API for the form's fields: an error of the list goes to its first slot. */
export function errorsToForm(errors: Record<string, string>): Record<string, string> {
	const mapped: Record<string, string> = {};
	for (const [key, message] of Object.entries(errors)) {
		const field =
			key === 'fallback_providers' || key.startsWith('fallback_providers.') ? slotName(0) : key;
		if (!(field in mapped)) mapped[field] = message;
	}
	return mapped;
}

let loaded: FormValues = {};

function remember(settings: AiSettings): FormValues {
	loaded = toForm(settings);
	return loaded;
}

/** Shown for the main provider and for a fallback. */
function forProvider(provider: string): { when: FieldDef['when'] } {
	return { when: { field: 'provider', equals: provider, alsoIn: slotNames } };
}

/** The provider's name above its fields, so a fallback's key is not taken for the main one. */
function heading(provider: ProviderName): FieldDef {
	const label = providers.find((entry) => entry.value === provider)?.label;
	return { name: `heading_${provider}`, kind: 'heading', label, ...forProvider(provider) };
}

function keyField(provider: string, help?: MessageKey, sentTo?: readonly string[]): FieldDef {
	return {
		name: `${provider}_api_key`,
		kind: 'secret',
		label: 'connections.field.apiKey',
		help,
		sentTo,
		...forProvider(provider)
	};
}

function modelField(provider: string, placeholder?: string, help?: MessageKey): FieldDef {
	return {
		name: `${provider}_model`,
		kind: 'text',
		label: 'ai.settings.model',
		help,
		placeholder,
		...forProvider(provider)
	};
}

function presetFields(): FieldDef[] {
	return presets.flatMap((preset): FieldDef[] => [
		heading(preset.value),
		keyField(preset.value, preset.help),
		modelField(
			preset.value,
			preset.placeholder,
			preset.value === 'openrouter' ? 'ai.settings.openrouterModelHelp' : undefined
		)
	]);
}

const slotLabels = [
	'ai.settings.fallback1',
	'ai.settings.fallback2',
	'ai.settings.fallback3'
] as const;

function fallbackSlots(): FieldDef[] {
	return slotNames.map((name, index): FieldDef => ({
		name,
		kind: 'select',
		label: slotLabels[index],
		help: index === 0 ? 'ai.settings.fallbacksHelp' : undefined,
		options: [{ value: '', label: 'ai.settings.none' }, ...providers]
	}));
}

export const aiSettings: SectionDef = {
	section: 'ai',
	title: 'ai.settings.title',
	description: 'ai.settings.description',
	fields: [
		{
			name: 'provider',
			kind: 'select',
			label: 'ai.settings.provider',
			options: [{ value: 'none', label: 'ai.settings.providerNone' }, ...providers]
		},
		...fallbackSlots(),
		heading('ollama'),
		{
			name: 'ollama_url',
			kind: 'url',
			label: 'connections.field.baseUrl',
			placeholder: 'http://ollama:11434',
			...forProvider('ollama')
		},
		keyField('ollama', 'ai.settings.ollamaApiKeyHelp', ['ollama_url']),
		modelField('ollama', 'qwen3:8b'),
		heading('ollama_cloud'),
		keyField('ollama_cloud', 'ai.settings.ollamaCloudApiKeyHelp'),
		modelField('ollama_cloud', 'gpt-oss:120b', 'ai.settings.cloudModelHelp'),
		heading('anthropic'),
		keyField('anthropic', 'ai.settings.anthropicApiKeyHelp'),
		modelField('anthropic', 'claude-opus-5-5', 'ai.settings.anthropicModelHelp'),
		heading('gemini'),
		keyField('gemini', 'ai.settings.geminiApiKeyHelp'),
		modelField('gemini', 'gemini-flash-latest', 'ai.settings.geminiModelHelp'),
		...presetFields(),
		heading('openai_compatible'),
		{
			name: 'openai_compatible_url',
			kind: 'url',
			label: 'connections.field.baseUrl',
			help: 'ai.settings.openaiCompatibleUrlHelp',
			placeholder: 'http://litellm:4000/v1',
			...forProvider('openai_compatible')
		},
		keyField('openai_compatible', 'ai.settings.openaiCompatibleApiKeyHelp', [
			'openai_compatible_url'
		]),
		modelField('openai_compatible'),
		{ name: 'heading_limits', kind: 'heading', label: 'ai.settings.limits' },
		{
			name: 'max_tokens_per_day',
			kind: 'number',
			label: 'ai.settings.maxTokensPerDay',
			help: 'ai.settings.maxTokensPerDayHelp',
			min: 1000,
			max: 100000000,
			step: 1000,
			nullable: true
		},
		{
			name: 'max_cost_per_month_usd',
			kind: 'number',
			label: 'ai.settings.maxCostPerMonth',
			help: 'ai.settings.maxCostPerMonthHelp',
			min: 0,
			max: 10000,
			step: 0.5,
			nullable: true
		},
		{
			name: 'max_output_tokens',
			kind: 'number',
			label: 'ai.settings.maxOutputTokens',
			help: 'ai.settings.maxOutputTokensHelp',
			min: 256,
			max: 64000,
			step: 256
		}
	],
	load: async () => remember(await getSection<AiSettings>('ai')),
	save: async (changes) =>
		remember(await updateSection<AiSettings>('ai', fromForm(changes, loaded))),
	test: (changes) => testAi(fromForm(changes, loaded)),
	testLabel: 'ai.settings.test',
	errorsOf: (error) => errorsToForm(fieldErrors(error))
};
