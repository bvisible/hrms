<template>
	<div class="h-12 bg-white border-b px-12 flex items-center">
		<div class="flex items-center space-x-1.5">
			<!-- //// Neoffice — upstream 16: /desk/hr-setup, a workspace our menu does not have (see app_home in hrms/hooks.py) -->
			<a href="/desk/hr" class="text-gray-600 hover:text-gray-700 flex items-center">
				<FrappeHRLogo class="h-6 w-6 mr-2.5" />
				Frappe HR
			</a>
			<FeatherIcon name="chevron-right" class="h-4 w-4" />
			<span class="font-medium">Roster</span>
		</div>
		<!-- //// Neoffice — added: the tasks between colleagues, for an account that has them (TasksButton.vue); it takes the place at the right -->
		<TasksButton class="ml-auto mr-5" />
		<Dropdown
			:class="{ 'ml-auto': !hasTasks }"
			:options="[
				{
					label: 'My Account',
					onClick: () => goTo('/me'),
				},
				{
					label: 'Log Out',
					onClick: () => logout.submit(),
				},
				{
					label: 'Switch to Desk',
					onClick: () => goTo('/app'),
				},
			]"
		>
			<Avatar
				:label="props.user?.full_name"
				:image="props.user?.user_image"
				size="lg"
				class="cursor-pointer"
			/>
		</Dropdown>
	</div>
</template>

<script setup lang="ts">
import { FeatherIcon, Dropdown, Avatar, createResource } from "frappe-ui";
import FrappeHRLogo from "../icons/FrappeHRLogo.vue";
import TasksButton from "./TasksButton.vue"; //// Neoffice — the tasks between colleagues

import { User } from "../views/Home.vue";
import { goTo, raiseToast } from "../utils";

const props = defineProps<{
	user: User;
}>();

//// Neoffice — the page carries the door of the tasks for an account that has them, and for nobody else
const hasTasks = Boolean((window as unknown as { neoTasks?: object }).neoTasks);

// RESOURCES

const logout = createResource({
	url: "logout",
	onSuccess() {
		goTo("/login");
	},
	onError(error: { messages: string[] }) {
		raiseToast("error", error.messages[0]);
	},
});
</script>
