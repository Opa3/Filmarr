import type { Episode } from '#lib/api/titles.ts';
import type { Badge } from './status.ts';

export type EpisodeWord = 'there' | 'downloading' | 'missing' | 'upcoming' | 'unmonitored';

export const episodeWords: Record<EpisodeWord, Badge> = {
	there: { label: 'titles.episode.there', tone: 'ok' },
	downloading: { label: 'titles.episode.downloading', tone: 'busy' },
	missing: { label: 'titles.episode.missing', tone: 'warn' },
	upcoming: { label: 'titles.episode.upcoming', tone: 'muted' },
	unmonitored: { label: 'titles.episode.unmonitored', tone: 'muted' }
};

/** One episode in one word, as Sonarr sees it right now. */
export function episodeWord(episode: Episode, now: Date = new Date()): EpisodeWord {
	if (episode.has_file) return 'there';
	if (episode.downloading) return 'downloading';
	const aired = episode.aired_at ?? episode.air_date;
	if (aired === null || new Date(aired).getTime() > now.getTime()) return 'upcoming';
	if (!episode.monitored) return 'unmonitored';
	return 'missing';
}
