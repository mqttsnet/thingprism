"""The platform's log: what happened, which step failed, why, and what helps.

Code writes it through ``core.trace``; this module keeps the events, shows them (list, one trace, a
live stream), exports them for a maintainer, and forgets them after a while. Everything stored here
has been through ``core.redact``.
"""
