# //// Neoffice — added file (no upstream equivalent). What a has_permission hook answers when it has nothing against the act.
"""The answer of a `has_permission` hook that leaves the act to the roles.

A hook only refuses, on both engines: what the role permissions do not give stays refused. Frappe 15 takes a None as « nothing to
say » and asks the next hook; any other value ends the reading. Frappe 16 takes every falsy value as a refusal, None included, and
asks the next hook on True: a hook that kept answering None there refused every document to every account that is not Administrator.
This fork has to run on both, and it is installed without the theme that carries the same helper, so the two lines live here.
"""

import frappe


def no_objection():
	"""True on Frappe 16 and later, None before."""
	return True if int(str(frappe.__version__).split(".")[0]) >= 16 else None
