<!-- //// Neoffice — added file (no upstream equivalent): the way to the tasks between colleagues (neoffice_theme/tasks). This application has no
     //// shared menu, where they have their line: the page carries the door of their drawer (index.html), written by the server for an account
     //// that has tasks and for nobody else, and this icon opens it. Its number is all that waits, red when something is urgent, clay when
     //// something is new or for today, grey when all of it can wait: the menu's own three tones (28.12.2026: it replaces a tab at the edge of the
     //// screen, too heavy). -->
<template>
	<button
		v-if="door"
		type="button"
		data-neo-tasks
		class="relative inline-block"
		:aria-label="counts.waiting ? `${__('Tasks')} (${counts.waiting})` : __('Tasks')"
		:title="__('Tasks')"
		@click="door.open({})"
	>
		<FeatherIcon name="check-square" class="h-6 w-6" />
		<span
			v-if="counts.waiting"
			class="absolute -top-1.5 -end-2 rounded-full border border-white px-1 text-center font-bold"
			:style="{ minWidth: '17px', height: '17px', fontSize: '10px', lineHeight: '15px', ...tone }"
		>
			{{ counts.waiting > 99 ? "99+" : counts.waiting }}
		</span>
	</button>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, ref } from "vue"
import { FeatherIcon } from "frappe-ui"

const __ = inject("$translate")
const door = window.neoTasks
const counts = ref({})
const tone = computed(() =>
	counts.value.urgent
		? { background: "#c2410c", color: "#fff" }
		: counts.value.now
		? { background: "#c2723f", color: "#fff" }
		: { background: "#e8e3da", color: "#524b41" }
)
const stop = door?.watch?.((said) => (counts.value = said))
onBeforeUnmount(() => stop?.())
</script>
