import MonitorPlay from '@lucide/svelte/icons/monitor-play';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/playback',
	label: 'playback.nav',
	icon: MonitorPlay,
	group: 'media',
	order: 50
} satisfies NavEntry;
