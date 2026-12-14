# Recorded model answers (LAN-190)

OpenAI-compatible `/v1/chat/completions` envelopes used by `tests/test_lan190_assist.py`. CI never
calls a real model: the tests replay these through a fake transport. They are hand-written in the
shape LM Studio returns, not recorded from production data. `{host}` in an answer is replaced by the
test with the pseudonym the model was actually sent, so the restore step can be checked.
