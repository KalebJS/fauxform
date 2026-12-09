# formmask-generators

Deterministic fake values for formmask: names, emails, phones, digits, dates,
addresses, companies, constants and procedural signatures.

`seed_for(config_name, input_name, run_seed)` derives a per-document seed, and
`ValueCache` gives fields that share a generator `key` the same value. There is
no global randomness or time-based input.
