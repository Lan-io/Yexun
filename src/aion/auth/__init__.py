"""Personal cockpit accounts (LAN-213): store, passwords, sessions, audit. Stdlib only.

Does not collect, does not call a model, does not read the data root. See ``docs/accounts.md``.
"""

IDLE_HEADER = "X-Aion-Idle"  # seconds since the person last did something, from the page (LAN-235)
