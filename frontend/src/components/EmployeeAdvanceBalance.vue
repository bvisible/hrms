<template>
	<div
		class="flex flex-col bg-white rounded mt-5 overflow-auto"
		v-if="props.items?.length"
	>
		<router-link
			v-for="link in props.items"
			:key="link.name"
			:to="{ name: 'EmployeeAdvanceDetailView', params: { id: link.name } }"
			class="flex flex-row p-3.5 items-center justify-between border-b cursor-pointer"
		>
			<EmployeeAdvanceItem :doc="link" />
		</router-link>

		<router-link
			:to="{ name: 'EmployeeAdvanceFormView' }"
			v-slot="{ navigate }"
		>
			<div class="flex flex-col bg-white w-full py-5 px-3.5 mt-0 border-none">
				<Button @click="navigate" variant="subtle" class="py-5 text-base">
					{{ __("Request an Advance") }}
				</Button>
			</div>
		</router-link>
	</div>
	<!-- //// Neoffice — upstream offers « Request an Advance » under a list that holds one already: whoever has none, the person who needs it, read
	     « You have no advances » and found no way to ask. The same button stands here. -->
	<div v-else class="flex flex-col items-center">
		<EmptyState :message="__('You have no advances')" />
		<router-link
			:to="{ name: 'EmployeeAdvanceFormView' }"
			v-slot="{ navigate }"
		>
			<Button @click="navigate" variant="subtle" class="w-full py-5 text-base">
				{{ __("Request an Advance") }}
			</Button>
		</router-link>
	</div>
</template>

<script setup>
import EmployeeAdvanceItem from "@/components/EmployeeAdvanceItem.vue"
import { inject } from "vue"

const __ = inject("$translate")
const props = defineProps({
	items: {
		type: Array,
	},
})
</script>
