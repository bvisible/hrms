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
import { ref, watch, inject, computed } from "vue"

import FormView from "@/components/FormView.vue"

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

const companyCurrency = computed(() =>
	getCompanyCurrency(employeeAdvance.value.company)
)

// get form fields
const formFields = createResource({
	url: "hrms.api.get_doctype_fields",
	params: { doctype: "Employee Advance" },
	transform(data) {
		const fields = getFilteredFields(data)
		return applyFilters(fields)
	},
	onSuccess(_) {
		if (!props.id) employeeCurrency.reload() //// Neoffice — `if (!props.id)`: an advance already made keeps its currency
		advanceAccount.reload()
	},
})
formFields.reload()

//// Neoffice — upstream asks get_employee_currency, the salary structure alone: an employee without one got a 417, an
//// empty mandatory currency and a currency list they may not read, so no advance could be saved (maintenance#3360).
//// hrms.api.get_advance_currency gives the company's currency then.
const employeeCurrency = createResource({
	url: "hrms.api.get_advance_currency",
	onSuccess(data) {
		employeeAdvance.value.currency = data
	}, //// Neoffice — upstream also asks for the exchange rate here (the watch below does) and has an onError
})

const exchangeRate = createResource({
	url: "erpnext.setup.utils.get_exchange_rate",
	onSuccess(data) {
		employeeAdvance.value.exchange_rate = data
	},
})

const advanceAccount = createResource({
	url: "hrms.api.get_advance_account",
	params: { company: employeeAdvance.value.company },
	onSuccess(data) {
		employeeAdvance.value.advance_account = data
	},
})

// form scripts
//// Neoffice — upstream watches the currency alone. The company's own currency can come second: the rate was then asked
//// for « to nothing », came back empty, and « Exchange Rate is mandatory » refused the advance (maintenance#3360).
watch([() => employeeAdvance.value.currency, companyCurrency], () => setExchangeRate())

// helper functions
function getFilteredFields(fields) {
	// reduce noise from the form view by excluding unnecessary fields
	// eg: employee and other details can be fetched from the session user
	const excludeFields = ["naming_series"]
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
			let currencies = [employeeAdvance.value.currency]
			if (employeeAdvance.value.currency != companyCurrency.value)
				currencies.push(companyCurrency.value)

			field.linkFilters = {
				company: employeeAdvance.value.company,
				is_group: 0,
				root_type: "Asset",
				account_type: "Receivable",
				account_currency: ["in", currencies],
			}
		}

		return field
	})
}

function setExchangeRate() {
	if (!employeeAdvance.value.currency || !companyCurrency.value) return //// Neoffice — `|| !companyCurrency.value`, see the watch
	const exchange_rate_field = formFields.data?.find(
		(field) => field.fieldname === "exchange_rate"
	)

	if (employeeAdvance.value.currency === companyCurrency.value) {
		employeeAdvance.value.exchange_rate = 1
		exchange_rate_field.hidden = 1
	} else {
		exchangeRate.fetch({
			from_currency: employeeAdvance.value.currency,
			to_currency: companyCurrency.value,
		})
		exchange_rate_field.hidden = 0
	}
}

function validateForm() {}
</script>
