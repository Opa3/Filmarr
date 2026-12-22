// Helpers for the statistics page (FP-19): numbers, periods, chart scales.

import { statsPeriods, type StatsPeriod } from '#lib/api/stats.ts';

/** One row of a ranked list (`BarList.svelte`). */
export interface BarRow {
	key: string;
	label: string;
	/** Second line in muted ink, e.g. the size. */
	detail?: string;
	value: number;
	/** The value as text, at the end of the row. */
	display: string;
	/** Where the label leads, e.g. the page of the title. */
	href?: string;
}

/** One column of a stacked chart: a day, week or month. */
export interface Column {
	key: string;
	/** Under the column: "7.12." or "Dez". */
	short: string;
	/** In the tooltip and the table: "Woche ab 7. Dezember 2026". */
	long: string;
	/** One value per series, in the order of the series. */
	values: number[];
}

/** One series of a stacked chart: its name and the class that paints its marks. */
export interface Series {
	key: string;
	label: string;
	/** Tailwind background class, e.g. `bg-chart-1`. */
	mark: string;
}

export const defaultPeriod: StatsPeriod = 'weeks';

/** The period in the address (`?period=days`), the default when there is none or it is unknown. */
export function readPeriod(params: Pick<URLSearchParams, 'get'>): StatsPeriod {
	const value = params.get('period');
	return statsPeriods.find((period) => period === value) ?? defaultPeriod;
}

/** The address for a period; the default needs none. */
export function periodSearch(period: StatsPeriod): string {
	return period === defaultPeriod ? '' : `?period=${period}`;
}

/** Whole numbers with the locale's grouping: 12.345 / 12,345. */
export function formatCount(value: number, locale: string): string {
	return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value);
}

/** `YYYY-MM-DD` as a date at noon UTC: no time zone moves it into the day next to it. */
function dayDate(day: string): Date {
	const [year, month, number] = day.split('-').map(Number);
	return new Date(Date.UTC(year, month - 1, number, 12));
}

/** Under a column: "10.12." for days and weeks, "Dez" for months. */
export function bucketShort(start: string, period: StatsPeriod, locale: string): string {
	const options: Intl.DateTimeFormatOptions =
		period === 'months'
			? { month: 'short', timeZone: 'UTC' }
			: { day: 'numeric', month: 'numeric', timeZone: 'UTC' };
	return new Intl.DateTimeFormat(locale, options).format(dayDate(start));
}

/**
 * In the tooltip and the table: "Donnerstag, 10. Dezember 2026", the first day of a week
 * ("10. Dezember 2026", the page says "Woche ab"), or "Dezember 2026".
 */
export function bucketLong(start: string, period: StatsPeriod, locale: string): string {
	const options: Intl.DateTimeFormatOptions =
		period === 'months'
			? { month: 'long', year: 'numeric', timeZone: 'UTC' }
			: period === 'weeks'
				? { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }
				: { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' };
	return new Intl.DateTimeFormat(locale, options).format(dayDate(start));
}

/**
 * The top of a chart's scale: the smallest 1, 2, 4, 6, 8 or 10 times a power of ten that is at
 * least `max`, so the middle line of the scale is a round number too. A scale for whole numbers
 * reaches at least 2. Zero stays zero (an empty chart).
 */
export function countTop(max: number): number {
	if (!(max > 0)) return 0;
	const power = 10 ** Math.floor(Math.log10(max));
	for (const step of [1, 2, 4, 6, 8, 10]) {
		if (step * power >= max) return Math.max(2, step * power);
	}
	return 10 * power;
}

const KIB = 1024;

/**
 * The top of a scale of sizes: round in the unit the largest value is shown in (GB, TB), with
 * finer steps than for counts, since half of it may be a fraction ("640 GB" under "1,25 TB").
 */
export function byteTop(max: number): number {
	if (!(max > 0)) return 0;
	let unit = 1;
	while (max / unit >= KIB && unit < KIB ** 4) unit *= KIB;
	const value = max / unit;
	const power = 10 ** Math.floor(Math.log10(value));
	for (const step of [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) {
		if (step * power >= value) return step * power * unit;
	}
	return 10 * power * unit;
}

/** Part of the whole, from 0 to 1, for the length of a bar. */
export function fraction(value: number, whole: number): number {
	if (!(whole > 0)) return 0;
	return Math.min(1, Math.max(0, value / whole));
}

/** The sum of a column. */
export function columnTotal(column: Pick<Column, 'values'>): number {
	return column.values.reduce((sum, value) => sum + value, 0);
}

/** Which column labels to show: all up to twelve columns, else every fifth from the newest. */
export function labelled(index: number, count: number): boolean {
	return count <= 12 || (count - 1 - index) % 5 === 0;
}

/**
 * The first `limit` rows as they are, the rest folded into one row (`other` builds it), so a
 * long tail of qualities does not push the list off the page.
 */
export function foldRows<T>(rows: T[], limit: number, other: (rest: T[]) => T): T[] {
	if (rows.length <= limit) return rows;
	return [...rows.slice(0, limit - 1), other(rows.slice(limit - 1))];
}
