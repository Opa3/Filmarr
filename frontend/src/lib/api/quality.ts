/**
 * Quality rules (FP-21.4, backend/src/filmarr/api/v1/quality.py, docs/qualitaet.md). The rules
 * themselves are the settings section `quality`; this is what Filmarr did with them: the profile
 * in each service, how many titles are on it, what Seerr gives a new title.
 */
import { ApiError, apiRequest } from './client.ts';

/** Section "quality" (backend/src/filmarr/core/settings/sections/quality.py). */
export interface QualitySettings {
	/** Off: Filmarr changes nothing in Radarr, Sonarr and Bazarr. */
	enabled: boolean;
	/** Lines: 480, 720, 1080 or 2160. */
	min_resolution: number;
	max_resolution: number;
	upgrades: boolean;
	/** Largest release in GB; 0: no limit. */
	max_movie_gb: number;
	max_episode_gb: number;
	max_season_gb: number;
	/** Two letters, the most wanted first. */
	audio_languages: string[];
	audio_original: boolean;
	audio_required: boolean;
	subtitle_languages: string[];
	subtitle_skip_if_audio: boolean;
}

/** The services the rules are written to. */
export type QualityService = 'radarr' | 'sonarr' | 'bazarr';

/** `skipped`: nothing to do there (see `reason`); `failed`: see `error`. */
export type OutcomeState = 'done' | 'unchanged' | 'skipped' | 'failed';

/** What was written to one service: formats, profile, old formats removed; languages, default. */
export type Change = 'formats' | 'profile' | 'removed' | 'languages' | 'default';

export interface Outcome {
	service: QualityService;
	state: OutcomeState;
	profile_id: number | null;
	changed: Change[];
	/** `skipped`: `no_connection` or `no_languages`. */
	reason: string | null;
	/** `failed`: English, without credentials. */
	error: string | null;
}

export interface QualityReport {
	at: string;
	actor: string;
	outcomes: Outcome[];
}

export interface Counts {
	on_profile: number;
	total: number;
	to_move: number;
	/** The titles that are not on it, by the profile they are on now (empty name: none). */
	by_profile: Record<string, number>;
}

export interface ServiceCheck {
	service: QualityService;
	connected: boolean;
	/** The profile "Filmarr" in the service; `null`: not there yet. */
	profile_id: number | null;
	counts: Counts | null;
	/** The service could not be asked: English. */
	error: string | null;
}

/** The profile Seerr gives a title it adds, against the one Filmarr keeps. */
export interface SeerrCheck {
	service: 'radarr' | 'sonarr';
	server: string;
	default_profile_id: number | null;
	ok: boolean;
}

export interface QualityStatus {
	enabled: boolean;
	services: ServiceCheck[];
	seerr: SeerrCheck[];
	/** Seerr could not be asked: English. */
	seerr_error: string | null;
	/** The last time the rules were written, since the start of Filmarr. */
	last: QualityReport | null;
}

/** Per service how many titles are not on the profile yet. */
export interface QualityPlan {
	services: Partial<Record<QualityService, Counts>>;
}

export interface QualityApplied {
	report: QualityReport;
	/** Per service how many titles were put on the profile. */
	moved: Partial<Record<QualityService, number>>;
	/** A service that could not move its titles, with the reason (English). */
	failed: Partial<Record<QualityService, string>>;
}

export function getQualityStatus(): Promise<QualityStatus> {
	return apiRequest<QualityStatus>('/quality');
}

/** Write the rules to the services now. Moves no title. */
export function syncQuality(): Promise<QualityReport> {
	return apiRequest<QualityReport>('/quality/sync', { method: 'POST' });
}

export function planQualityApply(): Promise<QualityPlan> {
	return apiRequest<QualityPlan>('/quality/apply/plan');
}

/** Write the rules and put every title that is not on the profile onto it. */
export function applyQuality(): Promise<QualityApplied> {
	return apiRequest<QualityApplied>('/quality/apply', { method: 'POST' });
}

/** Why a call was refused: `disabled` (the rules are off), `unreachable` (a service), `busy` (a
 * sync or an apply is running). */
export type QualityCode = 'disabled' | 'unreachable' | 'busy';

export function qualityCode(error: unknown): QualityCode | null {
	if (!(error instanceof ApiError)) return null;
	return error.code === 'disabled' || error.code === 'unreachable' || error.code === 'busy'
		? error.code
		: null;
}
