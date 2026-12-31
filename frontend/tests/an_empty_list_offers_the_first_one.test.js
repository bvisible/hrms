//// Neoffice — added file (no upstream equivalent). « You have no advances » stood alone: upstream's « Request an Advance » is
//// drawn under a list that holds one already, so the person who has none, who needs it, found no way to ask from there.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"

const component = readFileSync(new URL("../src/components/EmployeeAdvanceBalance.vue", import.meta.url), "utf8")

test("the button to ask for an advance stands under an empty list as under a full one", () => {
	const empty = component.slice(component.indexOf("v-else"))
	assert.match(empty, /You have no advances/)
	assert.match(empty, /name: 'EmployeeAdvanceFormView'/)
	assert.match(empty, /__\("Request an Advance"\)/)
	assert.equal(component.match(/__\("Request an Advance"\)/g).length, 2)
})
