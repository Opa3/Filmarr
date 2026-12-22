import { isVisible, initialState } from '#lib/settings/form.ts';
import { describe, expect, it } from 'vitest';
import { aiSettings, errorsToForm, fromForm, slotName, toForm } from './settings.ts';
import type { AiSettings } from '#lib/api/ai.ts';

const saved = {
	provider: 'gemini',
	fallback_providers: ['anthropic', 'ollama'],
	gemini_model: '',
	max_tokens_per_day: 500000,
	max_cost_per_month_usd: 10,
	max_output_tokens: 16000
} as unknown as AiSettings;

describe('section "ai" as a form', () => {
	it('spreads the fallback list over three slots', () => {
		const form = toForm(saved);

		expect(form.fallback_1).toBe('anthropic');
		expect(form.fallback_2).toBe('ollama');
		expect(form.fallback_3).toBe('');
		expect('fallback_providers' in form).toBe(false);
		expect(form.provider).toBe('gemini');
	});

	it('sends no list while no slot changed', () => {
		const form = toForm(saved);

		expect(fromForm({ max_output_tokens: 8000 }, form)).toEqual({ max_output_tokens: 8000 });
	});

	it('sends the whole list when one slot changed and closes gaps', () => {
		const form = toForm(saved);

		expect(fromForm({ fallback_2: '' }, form)).toEqual({ fallback_providers: ['anthropic'] });
		expect(fromForm({ fallback_3: 'groq' }, form)).toEqual({
			fallback_providers: ['anthropic', 'ollama', 'groq']
		});
		expect(fromForm({ fallback_1: '', fallback_2: '' }, form)).toEqual({
			fallback_providers: []
		});
	});

	it('maps an error of the list to the first slot', () => {
		expect(
			errorsToForm({ fallback_providers: 'bad', 'fallback_providers.1': 'worse', provider: 'x' })
		).toEqual({ fallback_1: 'bad', provider: 'x' });
		expect(slotName(2)).toBe('fallback_3');
	});

	it('shows the key of the main provider and of each fallback, and nothing else', () => {
		const state = initialState(toForm(saved), aiSettings.fields);
		const visible = () =>
			aiSettings.fields.filter((field) => isVisible(field, state)).map((field) => field.name);

		// main provider gemini, fallbacks anthropic and ollama
		expect(visible()).toEqual(
			expect.arrayContaining(['gemini_api_key', 'anthropic_api_key', 'ollama_api_key'])
		);
		expect(visible()).not.toContain('groq_api_key');
		expect(visible()).not.toContain('openai_compatible_url');

		state.text.fallback_3 = 'openai_compatible';
		expect(visible()).toContain('openai_compatible_url');
	});

	it('has a select for the provider whose choices the backend knows', () => {
		const provider = aiSettings.fields.find((field) => field.name === 'provider');

		expect(provider?.kind).toBe('select');
		expect(provider?.options?.map((option) => option.value)).toEqual([
			'none',
			'ollama',
			'ollama_cloud',
			'anthropic',
			'gemini',
			'deepseek',
			'moonshot',
			'qwen',
			'zai',
			'openrouter',
			'groq',
			'mistral',
			'xai',
			'openai',
			'openai_compatible'
		]);
	});
});
