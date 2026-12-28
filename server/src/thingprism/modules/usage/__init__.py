"""How many tokens were used, by day, account, project, model and computer.

One row per answer of a model (``usage_records``), as the provider reported it. Every sum is worked out
from these rows, so correcting a row corrects every number. What was asked and answered is never here,
and there is no cost: prices differ per provider and change all the time.
"""
