"""AI accounts: what they are, how they sign in, and how much is left of them.

- ``service``     the list, one account, its settings, and what other modules ask about it
- ``sign_ins``    signing in as a state machine; a device runs the official program
- ``quota``       what is left: readings, how old they are, and when to read again
- ``cooldown``    how long an account rests after an error (pure)
- ``transfer``    importing API keys from text, exporting the list without secrets
- ``otp``         one-time codes of an account's two-step sign-in

The sign-in of a subscription account lives only on the device that made it. The server keeps API keys
and one-time code secrets, sealed, and never sees the rest.
"""
