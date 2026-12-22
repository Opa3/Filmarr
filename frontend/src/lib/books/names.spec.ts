import { describe, expect, it } from 'vitest';
import { inLanguage, nameList, titleLines } from './names.ts';

describe('inLanguage', () => {
	it('takes the language of the page, else English, else German', () => {
		expect(inLanguage({ de: 'Der Wüstenplanet', en: 'Dune' }, 'de')).toBe('Der Wüstenplanet');
		expect(inLanguage({ de: 'Der Wüstenplanet', en: 'Dune' }, 'en')).toBe('Dune');
		expect(inLanguage({ en: 'Dune' }, 'de')).toBe('Dune');
		expect(inLanguage({ de: 'Der Wüstenplanet' }, 'en')).toBe('Der Wüstenplanet');
		expect(inLanguage({}, 'de')).toBe('');
	});
});

describe('titleLines', () => {
	it('adds the title in the other language when it differs', () => {
		expect(titleLines({ de: 'Der Wüstenplanet', en: 'Dune' }, 'de')).toEqual({
			main: 'Der Wüstenplanet',
			other: 'Dune'
		});
		expect(titleLines({ de: 'Dune', en: 'Dune' }, 'de')).toEqual({ main: 'Dune', other: null });
		expect(titleLines({ en: 'Dune' }, 'de')).toEqual({ main: 'Dune', other: null });
	});
});

describe('nameList', () => {
	it('joins names with commas and the word for "and"', () => {
		expect(nameList(['A'], 'and')).toBe('A');
		expect(nameList(['A', 'B'], 'and')).toBe('A and B');
		expect(nameList(['A', 'B', 'C'], 'und')).toBe('A, B und C');
		expect(nameList([], 'and')).toBe('');
	});
});
