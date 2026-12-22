import Film from '@lucide/svelte/icons/film';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/titles',
	label: 'titles.nav',
	icon: Film,
	group: 'media',
	order: 20,
	readers: true
} satisfies NavEntry;
