import type { TranscodingSettings } from '#lib/api/transcoding.ts';
import { changesFrom, initialState } from '#lib/settings/form.ts';
import { describe, expect, it } from 'vitest';
import { fromForm, localized, toForm, transcodingSettings } from './settings.ts';

const settings: TranscodingSettings = {
	enabled: true,
	automatic_new: false,
	automatic_existing: false,
	movies: true,
	series: true,
	target_resolution: 1080,
	large_files: false,
	large_gb_per_hour: 5,
	video_codec: 'h264',
	audio: 'aac',
	container: 'keep',
	quality: 'medium',
	keep_hdr: false,
	torrent_seed_hours: 72,
	delete_torrent: true,
	pause_while_watching: true,
	stop_while_watching: true,
	window: true,
	window_start: '02:00',
	window_end: '06:00',
	tdarr_cache: '/temp',
	path_map: ''
};

describe('the form of the converting', () => {
	it('has a field for every setting of the backend', () => {
		const fields = transcodingSettings.fields
			.filter((field) => field.kind !== 'heading')
			.map((field) => field.name);

		expect(fields.sort()).toEqual(Object.keys(settings).sort());
	});

	it('holds the resolution as text and sends it as a number', () => {
		const saved = toForm(settings);
		const state = initialState(saved, transcodingSettings.fields);
		expect(changesFrom(saved, state, transcodingSettings.fields)).toEqual({});

		state.text.target_resolution = '720';
		state.numbers.torrent_seed_hours = 24;
		const changes = changesFrom(saved, state, transcodingSettings.fields);

		expect(fromForm(changes)).toEqual({ target_resolution: 720, torrent_seed_hours: 24 });
	});

	it('puts the messages of the backend into the language of the page', () => {
		expect(
			localized('Value error, write paths as /path/in/radarr=/path/in/tdarr, more with ;')
		).not.toMatch(/write paths/);
		expect(localized('must be a time of day like 08:00')).not.toMatch(/must be/);
		expect(localized('must be a path like /temp')).not.toMatch(/must be/);
		expect(localized('something else')).toBe('something else');
	});
});
