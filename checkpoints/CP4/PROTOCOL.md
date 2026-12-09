# MergeFlow AI — CP4 Frozen Experimental & Verification Protocol

- **Protocol Version:** `cp4-v1.0.0`
- **Live Model:** `qwen2.5-coder:7b` (`temperature=0.0`, `seed=42`, `num_ctx=12288`, `keep_alive=10m`, `max_output_tokens=1200`)
- **Calibrated Timeouts:** `request_timeout=150.0s`, `wall_clock_seconds=675.0s`
- **Repair Format:** `structured-edits`
- **Execution Backend:** `hardened` (`hardened_trusted_evaluator` over `cp4-exec-proto-v1` + `cp4-broker-query-count-v1`)
- **Container Image:** `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (read-only rootfs, `--network=none`, `--cap-drop=ALL`, `no-new-privileges`, `65534:65534`, `/tmp` `noexec`)
- **Acceptance Policy:** `query_budget_only` (9-clause conjunction; Tier-2 latency exploratory on independent final unless explicitly escalated)
- **Receipt Schema:** `cp4-verification-receipt-v1`
- **Live Protocol SHA-256:** `9f38b905539478765bf6fa89f671327830af04a9104c87d1c2ef6ef8f07b4701`
- **Execution Protocol SHA-256:** `50aa6719f82783d87bfc55544df66f75ca090132d509a8c4c79586714e2330d9`
- **Experiment Manifest SHA-256:** `0f2cd16ee4af302a909b91ba26dc2dc0ce257362a7e613403870c47933ab4ae6`
