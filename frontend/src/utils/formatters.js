import { createDocumentResource } from "frappe-ui"

import dayjs from "@/utils/dayjs"
//// Neoffice — for `formatTimestamp` below (maintenance#3349)
import { __ } from "@/plugins/translationsPlugin"

const settings = createDocumentResource({
	doctype: "System Settings",
	name: "System Settings",
	auto: false,
})

export const formatCurrency = (value, currency) => {
	if (!currency) return value

	// hack: if value contains a space, it is already formatted
	if (value?.toString().trim().includes(" ")) return value

	const locale = settings.doc?.country == "India" ? "en-IN" : settings.doc?.language

	const formatter = Intl.NumberFormat(locale, {
		style: "currency",
		currency: currency,
		trailingZeroDisplay: "stripIfInteger",
		currencyDisplay: "narrowSymbol",
	})
	return (
		formatter
			.format(value)
			// add space between the digits and symbol
			.replace(/^(\D+)/, "$1 ")
			// remove extra spaces if any (added by some browsers)
			.replace(/\s+/, " ")
	)
}

//// Neoffice — upstream writes « 08:15 am yesterday » and « 08:15 am on 1 Dec » in English on every phone. Our `main.js`
//// gives dayjs the account's language: the time takes that language's own format, and the words are translated
//// (maintenance#3349). To remove when upstream does so.
export const formatTimestamp = (timestamp) => {
	const formattedTime = dayjs(timestamp).format("LT")

	if (dayjs(timestamp).isToday()) return formattedTime
	//// Neoffice — the words are translated
	else if (dayjs(timestamp).isYesterday()) return __("{0} yesterday", [formattedTime])
	else if (dayjs(timestamp).isSame(dayjs(), "year"))
		return __("{0} on {1}", [formattedTime, dayjs(timestamp).format("D MMM")])

	//// Neoffice — here too, with the year
	return __("{0} on {1}", [formattedTime, dayjs(timestamp).format("D MMM, YYYY")])
}
