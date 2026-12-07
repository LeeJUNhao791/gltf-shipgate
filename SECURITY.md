# Security

This alpha reads untrusted GLB bytes and JSON contracts. It does not execute
asset scripts, fetch URIs, launch an engine, decode full images or modify inputs.
External resources and symlink/reparse paths are refused. Read limits come from
the fixed parsers, and reports exclude arbitrary asset strings and host paths.
Before either parser runs, bounded GLB JSON is checked iteratively for valid
child indices and a global single-parent, acyclic node forest. This rejects
inactive shared-child DAGs that caused repeated work in the upstream resource
traversal; the original vendor sources remain unchanged.

The supported profile is intentionally narrow and is not a complete glTF schema
validator, sandbox, pixel decoder or protection against all filesystem races.
Use process resource limits when inspecting adversarial files at scale. An
`unable` result is never an asset pass. Resource estimates are not runtime limits.

Before reporting a suspected vulnerability, retain a minimal redistributable
reproducer, Python/tool version, input hash, expected behavior and actual exit
code. Do not publish confidential models or exploitation details in an issue.
Use the repository host's private vulnerability reporting if available. No
private reporting service or response SLA is promised by this unpublished alpha.
