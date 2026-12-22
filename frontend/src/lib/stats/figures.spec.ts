import { describe, expect, it } from 'vitest';
import {
	bucketLong,
	bucketShort,
	byteTop,
	columnTotal,
	countTop,
	foldRows,
	fraction,
	labelled,
	periodSearch,
	readPeriod
} from './figures.ts';

const GB = 1024 ** 3;

describe('readPeriod and periodSearch', () => {
	it('read the period from the address, weeks without one or with an unknown one', () => {
		expect(readPeriod(new URLSearchParams('period=days'))).toBe('days');
		expect(readPeriod(new URLSearchParams('period=months'))).toBe('months');
		expect(readPeriod(new URLSearchParams('period=years'))).toBe('weeks');
		expect(readPeriod(new URLSearchParams())).toBe('weeks');
	});

	it('leave the default out of the address', () => {
		expect(periodSearch('weeks')).toBe('');
		expect(periodSearch('days')).toBe('?period=days');
	});
});

describe('countTop', () => {
	it('rounds up so that the middle of the scale is a whole number', () => {
		expect(countTop(0)).toBe(0);
		expect(countTop(1)).toBe(2);
		expect(countTop(3)).toBe(4);
		expect(countTop(5)).toBe(6);
		expect(countTop(9)).toBe(10);
		expect(countTop(11)).toBe(20);
		expect(countTop(250)).toBe(400);
		expect(countTop(1000)).toBe(1000);
	});
});

describe('byteTop', () => {
	it('rounds in the unit the largest value is shown in', () => {
		expect(byteTop(0)).toBe(0);
		expect(byteTop(58 * GB)).toBe(60 * GB);
		expect(byteTop(197 * GB)).toBe(200 * GB);
		expect(byteTop(7 * GB)).toBe(8 * GB);
		expect(byteTop(300 * 1024 ** 2)).toBe(300 * 1024 ** 2);
		expect(byteTop(1.01 * 1024 ** 4)).toBe(1.25 * 1024 ** 4);
		expect(byteTop(1.6 * 1024 ** 4)).toBe(2 * 1024 ** 4);
	});
});

describe('bucketShort and bucketLong', () => {
	it('name days, weeks and months in the language of the page', () => {
		expect(bucketShort('2026-12-07', 'weeks', 'de')).toBe('7.12.');
		expect(bucketShort('2026-12-01', 'months', 'de')).toBe('Dez');
		expect(bucketLong('2026-12-10', 'days', 'de')).toBe('Donnerstag, 10. Dezember 2026');
		expect(bucketLong('2026-12-07', 'weeks', 'de')).toBe('7. Dezember 2026');
		expect(bucketLong('2026-12-01', 'months', 'en')).toBe('December 2026');
	});
});

describe('labelled', () => {
	it('labels every column up to twelve, else every fifth from the newest', () => {
		expect(Array.from({ length: 12 }, (_, index) => labelled(index, 12)).every(Boolean)).toBe(true);
		const shown = Array.from({ length: 30 }, (_, index) => index).filter((index) =>
			labelled(index, 30)
		);
		expect(shown).toEqual([4, 9, 14, 19, 24, 29]);
	});
});

describe('foldRows', () => {
	it('keeps short lists and folds the tail of long ones into one row', () => {
		const other = (rest: number[]) => rest.reduce((sum, value) => sum + value, 0) * 100;
		expect(foldRows([1, 2, 3], 3, other)).toEqual([1, 2, 3]);
		expect(foldRows([1, 2, 3, 4, 5], 3, other)).toEqual([1, 2, 1200]);
	});
});

describe('columnTotal and fraction', () => {
	it('add the parts of a column and measure a bar against the top', () => {
		expect(columnTotal({ values: [2, 3, 0] })).toBe(5);
		expect(fraction(5, 10)).toBe(0.5);
		expect(fraction(5, 0)).toBe(0);
		expect(fraction(20, 10)).toBe(1);
	});
});
