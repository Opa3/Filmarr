import Captions from '@lucide/svelte/icons/captions';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/subtitles',
	label: 'subtitles.nav',
	icon: Captions,
	group: 'media',
	order: 40,
	readers: true
} satisfies NavEntry;
