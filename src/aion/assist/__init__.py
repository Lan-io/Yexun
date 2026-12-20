"""Model side-commentary base (Phase 7, LAN-190). Off by default.

Rules: ``AGENTS.md`` Hard Rules 「模型旁路解读」 and ``docs/assist.md``. In short: only a
separate job after the nightly batch (once a day, LAN-228) and the cockpit Q&A call a
model; the model never touches devices, runs commands or changes risk levels, scores or
report text; data leaves aiom only to a model host declared in ``config/settings.yaml``
``assist`` that accepts the use case's data level; hosts that do not take real names get
pseudonymized input that passed a leak scan; answers are checked by program before anything is kept.

Modules: ``settings`` (model hosts, data levels), ``pseudonym`` (pseudonyms and restore),
``client`` (OpenAI-compatible HTTP over stdlib ``urllib``), ``check`` (answer schema and
fact checks), ``run`` (one use case end to end, provenance). Nothing here is imported by
collection, the daily report, registration or the cockpit.
"""
