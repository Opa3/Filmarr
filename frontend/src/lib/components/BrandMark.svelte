<script lang="ts">
	/**
	 * The mark of Filmarr: an F whose stem is a strip of film, with the name next to it. Takes the
	 * colour of the text around it. The name is set in the text face (Hanken Grotesk, bold).
	 */
	let { large = false }: { large?: boolean } = $props();
</script>

<span
	class={[
		'inline-flex items-center leading-none font-bold tracking-tight text-fg',
		large ? 'gap-3 text-[1.75rem]' : 'gap-2.5 text-[1.1875rem]'
	]}
>
	<svg
		aria-hidden="true"
		viewBox="0 0 24 24"
		fill="currentColor"
		class={['shrink-0', large ? 'size-8' : 'size-[1.375rem]']}
	>
		<path
			fill-rule="evenodd"
			d="M3.300 2h4.400A1.300 1.300 0 0 1 9 3.300v17.400A1.300 1.300 0 0 1 7.700 22H3.300A1.300 1.300 0 0 1 2 20.700V3.300A1.300 1.300 0 0 1 3.300 2zm.900 2.050v2.600h2.600v-2.600zm0 6.650v2.600h2.600v-2.600zm0 6.650v2.600h2.600v-2.600z"
		/>
		<rect x="11" y="2" width="11" height="6" rx="1.3" />
		<rect x="11" y="10" width="7.5" height="6" rx="1.3" />
	</svg>
	<span>Film<span class="text-fg-faint">arr</span></span>
</span>
