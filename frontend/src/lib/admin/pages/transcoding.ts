import { transcodingSwitch } from '#lib/transcoding/switch.svelte.ts';
import Shrink from '@lucide/svelte/icons/shrink';
import type { NavEntry } from '../pages.ts';

/** Converting big files down with Tdarr: in the navigation only while it is switched on. */
export default {
	route: '/transcoding',
	label: 'transcoding.nav',
	icon: Shrink,
	group: 'operation',
	order: 17,
	shown: () => transcodingSwitch.on
} satisfies NavEntry;
