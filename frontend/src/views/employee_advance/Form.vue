<template>
	<ion-page>
		<ion-content :fullscreen="true">
			<FormView
				v-if="formFields.data"
				doctype="Employee Advance"
				v-model="employeeAdvance"
				:isSubmittable="true"
				:fields="formFields.data"
				:id="props.id"
				:showAttachmentView="true"
				@validateForm="validateForm"
			/>
		</ion-content>
	</ion-page>
</template>

<script setup>
import { IonPage, IonContent } from "@ionic/vue"
import { createResource } from "frappe-ui"
//// Neoffice — `computed` added: the currency of an advance, see below.
import { ref, inject, watch, computed } from "vue"

import FormView from "@/components/FormView.vue"
import { useCurrencyConversion } from "@/composables/useCurrencyConversion"
//// Neoffice — added: the currency of an advance, see below.
import { getCompanyCurrency } from "@/data/currencies"

const employee = inject("$employee")

const props = defineProps({
	id: {
		type: String,
		required: false,
	},
})

// object to store form data
const employeeAdvance = ref({
	employee: employee.data.name,
	employee_name: employee.data.employee_name,
	company: employee.data.company,
	department: employee.data.department,
})

// get form fields
const formFields = createResource({
	url: "hrms.api.get_doctype_fields",
	params: { doctype: "Employee Advance" },
	transform(data) {
		const fields = getFilteredFields(data)
		return applyFilters(fields)
	},
})
formFields.reload()

useCurrencyConversion(
	formFields,
	employeeAdvance,
	["paid_amount"]
)

//// Neoffice — upstream takes the currency from the salary structure alone: an employee without one got an error, an
//// empty mandatory currency and a currency list they may not read, so no advance could be saved (maintenance#3360).
//// The company's currency then.
//// Neoffice (16) — upstream 16 takes it from Employee.salary_currency when the advance is saved (fetch_from), which the
//// form does not show and which is empty for many employees: the form offers the salary currency, else the company's.
const companyCurrency = computed(() => getCompanyCurrency(employeeAdvance.value.company))
const salaryCurrency = ref(null)
createResource({
	url: "frappe.client.get_value",
	params: { doctype: "Employee", fieldname: ["salary_currency"], filters: { name: employee.data.name } },
	auto: true,
	onSuccess(data) {
		salaryCurrency.value = data?.salary_currency || ""
	},
	onError() {
		salaryCurrency.value = ""
	},
})
watch([salaryCurrency, companyCurrency], () => {
	if (props.id || employeeAdvance.value.currency || salaryCurrency.value === null) return
	const currency = salaryCurrency.value || companyCurrency.value
	if (currency) employeeAdvance.value.currency = currency
})

// helper functions
function getFilteredFields(fields) {
	// reduce noise from the form view by excluding unnecessary fields
	// eg: employee and other details can be fetched from the session user
	const excludeFields = ["naming_series", "base_paid_amount"]
	const extraFields = [
		"employee",
		"employee_name",
		"department",
		"company",
		"more_info_section",
		"pending_amount",
	]

	if (!props.id) excludeFields.push(...extraFields)

	return fields.filter((field) => !excludeFields.includes(field.fieldname))
}

function applyFilters(fields) {
	return fields.map((field) => {
		if (field.fieldname === "advance_account") {
			if (!employeeAdvance.value.currency) return field

			field.linkFilters = {
				root_type: "Asset",
				is_group: 0,
				account_type: "Receivable",
				account_currency: employeeAdvance.value.currency,
				company: employeeAdvance.value.company,
			}
		}

		return field
	})
}

watch(
	() => employeeAdvance.value.currency,
	() => {
		applyFilters(formFields.data)
	}
)

function validateForm() {}
</script>