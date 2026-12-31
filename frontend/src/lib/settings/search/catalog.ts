/**
 * What the search of the settings knows about the pages of the settings.
 *
 * A form (`SectionForm`) is searched field by field, from its definition: a field that gets a
 * label and a help text is found without anything more. What a page draws by hand (a card of
 * the sign-in, the services, the usage of the AI) is named here as a card: the id of the card on
 * the page, its title and text. The anchor of a field is the id of its input
 * (`<section>-<field>`), the anchor of a form is the id of its card (`<section>-title`).
 *
 * `catalog.spec.ts` looks into the pages and stops the tests when a page shows a form that is
 * not named here, so a new form cannot go unsearched.
 */
import { aiSettings } from '#lib/ai/settings.ts';
import { adviceSettings } from '#lib/ai/adviceSettings.ts';
import { suggestionsSettings } from '#lib/ai/suggestionsSettings.ts';
import { oidc } from '#lib/auth/oidc.ts';
import { bookSettings } from '#lib/books/settings.ts';
import { cleanupSettings } from '#lib/cleanup/settings.ts';
import { audioarr } from '#lib/connections/audioarr.ts';
import { connectionKinds } from '#lib/api/connections.ts';
import { kindTexts } from '#lib/connections/kinds.ts';
import { dashboard } from '#lib/dashboard/section.ts';
import { hermes } from '#lib/hermes/settings.ts';
import { hermesReports } from '#lib/hermes/reports.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import { interventionSettings } from '#lib/interventions/settings.ts';
import { email, language, matrix, ntfy, push, webhook } from '#lib/notifications/channels.ts';
import { summaryForm } from '#lib/notifications/summary.ts';
import { playbackSettings } from '#lib/playback/settings.ts';
import { qualitySettings } from '#lib/quality/settings.ts';
import { transcodingSettings } from '#lib/transcoding/settings.ts';
import { updates } from '#lib/updates/section.ts';
import type { SectionDef } from '../form.ts';
import { general } from '../general.ts';
import { settingsSearch } from './section.ts';

/**
 * A card a page draws by hand. The title is a message, or a name that reads the same in every
 * language (the name of a service).
 */
export interface CatalogCard {
	/** The id of the card on the page. */
	anchor: string;
	title: MessageKey | { name: string };
	text?: MessageKey;
	/** Words that find the card though they are not in its title or text. */
	keywords?: readonly MessageKey[];
}

export type CatalogPart = { form: SectionDef } | { card: CatalogCard };

const form = (def: SectionDef): CatalogPart => ({ form: def });
const card = (part: CatalogCard): CatalogPart => ({ card: part });

/** The names of the services as the page "Verbindungen" shows them. */
const serviceNames: Record<(typeof connectionKinds)[number], string> = {
	seerr: 'Seerr',
	radarr: 'Radarr',
	sonarr: 'Sonarr',
	sabnzbd: 'SABnzbd',
	qbittorrent: 'qBittorrent',
	prowlarr: 'Prowlarr',
	jellyfin: 'Jellyfin',
	bazarr: 'Bazarr',
	tdarr: 'Tdarr'
};

/** One card per kind of service: what Filmarr needs it for, and where its API key is found. */
const services = connectionKinds.map((kind) =>
	card({
		anchor: `connection-${kind}`,
		title: { name: serviceNames[kind] },
		text: kindTexts[kind].purpose,
		keywords: [
			kindTexts[kind].apiKey,
			'connections.field.baseUrl',
			'connections.field.apiKey',
			'connections.checkNow'
		]
	})
);

/** Every page of the settings by its route, top to bottom as the page shows its parts. */
export const catalog: Readonly<Record<string, readonly CatalogPart[]>> = {
	'/settings/general': [
		card({
			anchor: 'settings-display',
			title: 'settings.display.title',
			text: 'settings.display.text',
			keywords: ['language.label', 'theme.label']
		}),
		form(general),
		form(bookSettings)
	],
	'/settings/connections': [
		...services,
		form(audioarr),
		form(dashboard),
		form(settingsSearch),
		form(updates)
	],
	'/settings/security': [
		form(oidc),
		card({
			anchor: 'security-roles',
			title: 'security.roles.title',
			text: 'security.roles.text',
			keywords: [
				'security.roles.source',
				'security.roles.value',
				'security.roles.role',
				'security.roles.add'
			]
		}),
		card({
			anchor: 'security-account',
			title: 'security.account.title',
			keywords: [
				'security.account.current',
				'security.account.new',
				'security.account.repeat',
				'security.account.submit'
			]
		}),
		card({
			anchor: 'security-api-key',
			title: 'security.apiKey.title',
			text: 'security.apiKey.text',
			keywords: ['security.apiKey.create', 'security.apiKey.delete']
		}),
		card({
			anchor: 'security-sessions',
			title: 'security.sessions.title',
			text: 'security.sessions.text',
			keywords: ['security.sessions.revoke']
		})
	],
	'/settings/people': [
		card({
			anchor: 'people-list',
			title: 'people.list.title',
			text: 'people.list.text',
			keywords: ['people.list.add', 'people.edit', 'people.delete']
		})
	],
	'/settings/notifications': [
		card({
			anchor: 'notifications-overview',
			title: 'notifications.overview.title',
			text: 'notifications.overview.text'
		}),
		form(language),
		form(push),
		form(email),
		form(matrix),
		form(ntfy),
		form(webhook),
		card({
			anchor: 'notifications-rules',
			title: 'notifications.rules.title',
			text: 'notifications.rules.text',
			keywords: ['notifications.rules.group']
		}),
		form(summaryForm),
		card({
			anchor: 'notifications-log',
			title: 'notifications.log.title',
			text: 'notifications.log.text'
		})
	],
	'/settings/interventions': [form(interventionSettings)],
	'/settings/quality': [
		form(qualitySettings),
		card({
			anchor: 'state',
			title: 'quality.status.title',
			text: 'quality.status.text',
			keywords: ['quality.last.title']
		})
	],
	'/settings/transcoding': [form(transcodingSettings)],
	'/settings/ai': [
		form(aiSettings),
		form(suggestionsSettings),
		form(adviceSettings),
		card({ anchor: 'ai-usage', title: 'ai.usage.title', text: 'ai.usage.text' }),
		card({ anchor: 'ai-calls', title: 'ai.calls.title', text: 'ai.calls.text' })
	],
	'/settings/hermes': [
		form(hermes),
		form(hermesReports),
		card({ anchor: 'hermes-tools', title: 'hermes.tools.title', text: 'hermes.tools.text' })
	],
	'/settings/playback': [form(playbackSettings)],
	'/settings/cleanup': [form(cleanupSettings)]
};
