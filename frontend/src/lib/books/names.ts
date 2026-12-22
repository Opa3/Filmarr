/** Which language of a name by language is shown: the page's own, else the other one. */
export function inLanguage(names: Readonly<Record<string, string>>, locale: string): string {
	return names[locale] ?? names.en ?? names.de ?? Object.values(names)[0] ?? '';
}

/** The title in the language of the page, and the other one when it differs ("Dune"). */
export function titleLines(
	titles: Readonly<Record<string, string>>,
	locale: string
): { main: string; other: string | null } {
	const main = inLanguage(titles, locale);
	const rest = Object.entries(titles).find(
		([language, name]) => language !== locale && name !== main
	);
	return { main, other: rest ? rest[1] : null };
}

/** "A", "A and B", "A, B and C". */
export function nameList(names: readonly string[], and: string): string {
	if (names.length <= 1) return names.join('');
	return `${names.slice(0, -1).join(', ')} ${and} ${names[names.length - 1]}`;
}
