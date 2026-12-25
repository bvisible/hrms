//// Neoffice — added file (no upstream equivalent): what fetches for every createResource of the app.
//// frappe-ui (0.1.105) hands the whole options of a resource to frappeRequest, its onError included. A refused request
//// called it as the answer was read, again as the error was passed on, and the resource then calls it itself: each
//// « Error creating … » was stacked three times (maintenance#3360). The resource alone says it now.
//// Remove when the frappe-ui we take no longer calls onError in frappeRequest for a resource.
import { frappeRequest } from "frappe-ui"

export const resourceFetcher = (options) => frappeRequest({ ...options, onError: undefined })
