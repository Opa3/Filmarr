/**
 * The language model (FP-23, backend/src/filmarr/api/v1/ai.py, docs/ki.md). The provider, its
 * keys and the limits are the settings section `ai`; here are what it used, the log of its calls,
 * the connection test and the tasks of the AI features.
 */
import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';
import type { SectionChanges } from './settings.ts';

/** Section "ai" (backend/src/filmarr/core/settings/sections/ai.py), secrets as `<name>_set`. */
export interface AiSettings {
	/** `none` or one of the providers; nothing goes to a model while it is `none`. */
	provider: string;
	/** Asked in this order when the provider fails. */
	fallback_providers: string[];
	max_tokens_per_day: number | null;
	max_cost_per_month_usd: number | null;
	max_output_tokens: number;
	[field: string]: unknown;
}

export interface AiUsage {
	provider: string;
	model: string;
	/** A provider is chosen. */
	configured: boolean;
	tokens_24h: number;
	calls_24h: number;
	max_tokens_per_day: number | null;
	cost_month_usd: number;
	max_cost_per_month_usd: number | null;
	month_started: string;
}

/** `ok`, `invalid`, `refused`, `truncated`, `error` or `limit`. */
export type AiCallStatus = 'ok' | 'invalid' | 'refused' | 'truncated' | 'error' | 'limit';

export interface AiCall {
	id: number;
	created_at: string;
	/** What asked: `suggestions`, `ask`, `advice`. */
	feature: string;
	actor: string;
	provider: string;
	model: string;
	status: AiCallStatus;
	input_tokens: number;
	output_tokens: number;
	cost_usd: number | null;
	duration_ms: number;
	error: string | null;
	title_id: number | null;
	problem_id: number | null;
}

export function getAiUsage(): Promise<AiUsage> {
	return apiRequest<AiUsage>('/ai/usage');
}

export function getAiCalls(limit = 10): Promise<AiCall[]> {
	return apiRequest<AiCall[]>(`/ai/calls?limit=${limit}`);
}

/**
 * Tests the chosen provider and every fallback with the values of the form, saved or not.
 * Generates nothing where the provider's API allows that.
 */
export function testAi(changes: SectionChanges): Promise<ServiceStatus> {
	return apiRequest<ServiceStatus>('/ai/test', { method: 'POST', json: changes });
}

/** A queued or finished AI feature: poll `getAiTask` until `status` is not queued or running. */
export interface AiTask<T = unknown> {
	id: number;
	kind: string;
	status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
	created_at: string;
	finished_at: string | null;
	/** `null` until it is done; `false`: the model could not help, see `error`. */
	ok: boolean | null;
	error: string | null;
	value: T | null;
}

export function getAiTask<T = unknown>(id: number): Promise<AiTask<T>> {
	return apiRequest<AiTask<T>>(`/ai/tasks/${id}`);
}

/** Whether a task is over (finished, failed or cancelled). */
export function taskDone(task: AiTask): boolean {
	return task.status !== 'queued' && task.status !== 'running';
}
