---
name: completed-jobs
description: Count completed jobs from a batch of status events.
---

Return a JSON object with one integer field, `numerical_evidence`.
Use the events in the input. Ignore failed and pending events.

<!-- agent-eval:start -->
Count each completed event once.
<!-- agent-eval:end -->
