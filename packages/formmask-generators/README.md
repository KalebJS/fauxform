# formmask-generators

Deterministic fake values for formmask: names, emails, phones, digits, dates,
addresses, companies, constants and procedural signatures.

`seed_for(config_name, input_name, run_seed)` derives a per-document seed.  A
generator `key` is a document-scoped entity key: keyed person, contact, address,
date and signature values derive from one record, so first/last/full names,
email, phone, address parts, company and dates stay coherent.  Unkeyed fields
keep independent per-field values.  The `template` generator interpolates entity
attributes such as `{first}`, `{last}`, `{full_name}`, `{email}` and
`{date:%m/%d/%Y}`.

There is no global randomness or time-based input.
