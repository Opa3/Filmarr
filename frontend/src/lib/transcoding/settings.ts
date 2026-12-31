import { fieldErrors, getSection, updateSection, type SectionChanges } from '#lib/api/settings.ts';
import type { TranscodingSettings } from '#lib/api/transcoding.ts';
import { t } from '#lib/i18n/index.svelte.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { FieldDef, SectionDef } from '#lib/settings/form.ts';

/**
 * Section "transcoding": converting big files down with Tdarr (settings page "Verkleinern",
 * docs/verkleinern.md). The limits are the backend's (core/settings/sections/transcoding.py).
 *
 * A select holds text and the API takes a number for the resolution: `toForm` and `fromForm`
 * convert.
 */

export type FormValues = Record<string, unknown>;

export function toForm(settings: TranscodingSettings): FormValues {
	return { ...settings, target_resolution: String(settings.target_resolution) };
}

export function fromForm(changes: SectionChanges): SectionChanges {
	const sent = { ...changes };
	if ('target_resolution' in sent) sent.target_resolution = Number(sent.target_resolution);
	return sent;
}

/** The English messages of the backend that a person can run into, in the language of the page. */
const sayings: readonly (readonly [RegExp, MessageKey])[] = [
	[/write paths as/, 'transcoding.error.paths'],
	[/time of day/, 'transcoding.error.time'],
	[/must be a path/, 'transcoding.error.folder']
];

export function localized(message: string): string {
	const known = sayings.find(([pattern]) => pattern.test(message));
	return known ? t(known[1]) : message;
}

/** The choices of a select field, each with its message `transcoding.<group>.<value>`. */
function choices(group: string, values: readonly string[]): FieldDef['options'] {
	return values.map((value) => ({ value, label: `transcoding.${group}.${value}` as MessageKey }));
}

export const transcodingSettings: SectionDef = {
	section: 'transcoding',
	title: 'transcoding.settings.title',
	description: 'transcoding.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'transcoding.settings.enabled',
			help: 'transcoding.settings.enabled.hint'
		},
		{ name: 'heading_automatic', kind: 'heading', label: 'transcoding.settings.automatic' },
		{
			name: 'automatic_new',
			kind: 'toggle',
			label: 'transcoding.settings.automaticNew',
			help: 'transcoding.settings.automaticNew.hint'
		},
		{
			name: 'automatic_existing',
			kind: 'toggle',
			label: 'transcoding.settings.automaticExisting',
			help: 'transcoding.settings.automaticExisting.hint'
		},
		{ name: 'movies', kind: 'toggle', label: 'transcoding.settings.movies' },
		{ name: 'series', kind: 'toggle', label: 'transcoding.settings.series' },
		{ name: 'heading_format', kind: 'heading', label: 'transcoding.settings.format' },
		{
			name: 'target_resolution',
			kind: 'select',
			label: 'transcoding.settings.resolution',
			help: 'transcoding.settings.resolution.hint',
			options: choices('resolution', ['1080', '720'])
		},
		{
			name: 'large_files',
			kind: 'toggle',
			label: 'transcoding.settings.large',
			help: 'transcoding.settings.large.hint'
		},
		{
			name: 'large_gb_per_hour',
			kind: 'number',
			label: 'transcoding.settings.largeFrom',
			help: 'transcoding.settings.largeFrom.hint',
			min: 2,
			max: 50,
			step: 1,
			when: { field: 'large_files', equals: true }
		},
		{
			name: 'video_codec',
			kind: 'select',
			label: 'transcoding.settings.videoCodec',
			help: 'transcoding.settings.videoCodec.hint',
			options: choices('codec', ['h264', 'h265'])
		},
		{
			name: 'keep_hdr',
			kind: 'toggle',
			label: 'transcoding.settings.keepHdr',
			help: 'transcoding.settings.keepHdr.hint',
			when: { field: 'video_codec', equals: 'h265' }
		},
		{
			name: 'audio',
			kind: 'select',
			label: 'transcoding.settings.audio',
			help: 'transcoding.settings.audio.hint',
			options: choices('audio', ['aac', 'copy'])
		},
		{
			name: 'container',
			kind: 'select',
			label: 'transcoding.settings.container',
			help: 'transcoding.settings.container.hint',
			options: choices('container', ['keep', 'mp4'])
		},
		{
			name: 'quality',
			kind: 'select',
			label: 'transcoding.settings.quality',
			help: 'transcoding.settings.quality.hint',
			options: choices('quality', ['high', 'medium', 'small'])
		},
		{ name: 'heading_torrents', kind: 'heading', label: 'transcoding.settings.torrents' },
		{
			name: 'torrent_seed_hours',
			kind: 'number',
			label: 'transcoding.settings.seedHours',
			help: 'transcoding.settings.seedHours.hint',
			min: 0,
			max: 8760,
			step: 1
		},
		{
			name: 'delete_torrent',
			kind: 'toggle',
			label: 'transcoding.settings.deleteTorrent',
			help: 'transcoding.settings.deleteTorrent.hint'
		},
		{ name: 'heading_when', kind: 'heading', label: 'transcoding.settings.when' },
		{
			name: 'pause_while_watching',
			kind: 'toggle',
			label: 'transcoding.settings.pause',
			help: 'transcoding.settings.pause.hint'
		},
		{
			name: 'stop_while_watching',
			kind: 'toggle',
			label: 'transcoding.settings.stop',
			help: 'transcoding.settings.stop.hint',
			when: { field: 'pause_while_watching', equals: true }
		},
		{
			name: 'window',
			kind: 'toggle',
			label: 'transcoding.settings.window',
			help: 'transcoding.settings.window.hint'
		},
		{
			name: 'window_start',
			kind: 'text',
			label: 'transcoding.settings.windowStart',
			help: 'transcoding.settings.windowStart.hint',
			placeholder: '02:00',
			when: { field: 'window', equals: true }
		},
		{
			name: 'window_end',
			kind: 'text',
			label: 'transcoding.settings.windowEnd',
			placeholder: '06:00',
			when: { field: 'window', equals: true }
		},
		{ name: 'heading_tdarr', kind: 'heading', label: 'transcoding.settings.tdarr' },
		{
			name: 'tdarr_cache',
			kind: 'text',
			label: 'transcoding.settings.cache',
			help: 'transcoding.settings.cache.hint',
			placeholder: '/temp'
		},
		{
			name: 'path_map',
			kind: 'text',
			label: 'transcoding.settings.pathMap',
			help: 'transcoding.settings.pathMap.hint',
			placeholder: '/data/media=/media'
		}
	],
	load: async () => toForm(await getSection<TranscodingSettings>('transcoding')),
	save: async (changes) =>
		toForm(await updateSection<TranscodingSettings>('transcoding', fromForm(changes))),
	errorsOf: (error) =>
		Object.fromEntries(
			Object.entries(fieldErrors(error)).map(([field, message]) => [field, localized(message)])
		)
};
