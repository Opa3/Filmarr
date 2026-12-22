/**
 * The advice of the language model on an intervention (FP-23.2,
 * backend/src/filmarr/api/v1/advice.py, docs/ki.md): ask, then poll the task (`getAiTask` in
 * ai.ts). It names one of the options of the intervention; carrying it out is the person's.
 */
import type { AiTask } from './ai.ts';
import { apiRequest } from './client.ts';
import type { InterventionOption } from './interventions.ts';

export type Confidence = 'high' | 'medium' | 'low';

export interface Advice {
	problem_id: number;
	/** One of the options the intervention offers. */
	option: InterventionOption;
	confidence: Confidence;
	/** Why, in German, one or two sentences. */
	reason: string;
}

export type AdviceTask = AiTask<Advice>;

/** A second ask for the same intervention while one runs gives the running task. */
export function askAdvice(problemId: number): Promise<AdviceTask> {
	return apiRequest<AdviceTask>(`/problems/${problemId}/advice`, { method: 'POST' });
}
