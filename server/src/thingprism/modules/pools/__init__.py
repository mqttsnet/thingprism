"""Pools: several accounts used as one, and the rules for which of them is next.

``policy`` decides and knows neither the database nor the clock; ``service`` stores pools, asks the
policy, and records what happened. Everything that needs an account (the page, a launch, a running
window, the gateway) asks ``service``, so all of them give the same answer.
"""
