"""The rule catalogue: every change SpecGuard can report, its severity and why.

Each rule id maps to exactly one severity, so a rule id alone tells you how serious a
change is. Where the same kind of change has a different effect on the request side
(what clients send) and the response side (what clients receive), there are two rules
with a ``request-`` / ``response-`` prefix.
"""

BREAKING = "breaking"
POSSIBLY = "possibly-breaking"
SAFE = "safe"
SEVERITIES = (BREAKING, POSSIBLY, SAFE)
SEVERITY_RANK = {BREAKING: 0, POSSIBLY: 1, SAFE: 2}

# rule id -> (severity, group, plain-English explanation used in the rule table)
RULES = {
    # operations and paths
    "operation-removed": (BREAKING, "operations", "An endpoint/method was removed; clients calling it will get 404/405."),
    "operation-added": (SAFE, "operations", "A new endpoint/method; existing clients are unaffected."),
    "path-parameter-renamed": (POSSIBLY, "operations", "A path parameter was renamed. The URL clients call is the same, but generated SDKs change their argument names."),
    "operation-id-changed": (POSSIBLY, "operations", "operationId changed; generated SDK method names change."),
    "operation-deprecated": (SAFE, "operations", "The operation was marked deprecated; it still works."),
    "servers-changed": (POSSIBLY, "operations", "The server URLs changed; clients that use the spec's base URL may call the wrong host."),
    # parameters
    "request-parameter-removed": (POSSIBLY, "parameters", "A parameter was removed; clients still sending it may be ignored or rejected."),
    "request-parameter-added-required": (BREAKING, "parameters", "A new required parameter; existing clients do not send it."),
    "request-parameter-added-optional": (SAFE, "parameters", "A new optional parameter."),
    "request-parameter-became-required": (BREAKING, "parameters", "An optional parameter became required."),
    "request-parameter-became-optional": (SAFE, "parameters", "A required parameter became optional."),
    # request body
    "request-body-added-required": (BREAKING, "request body", "A required request body was added to an operation that had none."),
    "request-body-added-optional": (SAFE, "request body", "An optional request body was added."),
    "request-body-became-required": (BREAKING, "request body", "The request body became required."),
    "request-body-became-optional": (SAFE, "request body", "The request body became optional."),
    "request-body-removed": (POSSIBLY, "request body", "The request body was removed; clients still sending one may be rejected."),
    "request-media-type-removed": (BREAKING, "request body", "A request content type is no longer accepted."),
    "request-media-type-added": (SAFE, "request body", "A new request content type is accepted."),
    # schemas, request side
    "request-property-removed": (POSSIBLY, "request schema", "A request property was removed; clients still sending it may be ignored or rejected."),
    "request-property-added-required": (BREAKING, "request schema", "A new required request property; existing clients do not send it."),
    "request-property-added-optional": (SAFE, "request schema", "A new optional request property."),
    "request-property-became-required": (BREAKING, "request schema", "An optional request property became required."),
    "request-property-became-optional": (SAFE, "request schema", "A required request property became optional."),
    "request-enum-value-removed": (BREAKING, "request schema", "An allowed request value was removed (enum narrowed); clients sending it will be rejected."),
    "request-enum-value-added": (SAFE, "request schema", "A new allowed request value (enum widened)."),
    "request-format-changed": (BREAKING, "request schema", "A request value's format was added or changed (e.g. date -> date-time); values that were valid may now be rejected."),
    "request-format-removed": (SAFE, "request schema", "A request value's format restriction was removed."),
    "request-constraint-tightened": (BREAKING, "request schema", "A request validation rule got stricter (maxLength/maximum lowered, minLength/minimum raised, pattern/enum added...)."),
    "request-constraint-relaxed": (SAFE, "request schema", "A request validation rule got looser."),
    "request-became-non-nullable": (BREAKING, "request schema", "A request value can no longer be null."),
    "request-became-nullable": (SAFE, "request schema", "A request value may now be null."),
    "request-variant-removed": (BREAKING, "request schema", "A oneOf/anyOf alternative was removed from a request schema."),
    "request-variant-added": (SAFE, "request schema", "A oneOf/anyOf alternative was added to a request schema."),
    # schemas, both sides
    "type-changed": (BREAKING, "schema", "The JSON type changed (e.g. number -> string)."),
    "default-changed": (POSSIBLY, "schema", "The default value was added, removed or changed; clients that rely on the default get different behaviour."),
    # schemas, response side
    "response-property-removed": (BREAKING, "response schema", "A response property was removed; clients reading it will break."),
    "response-property-added": (SAFE, "response schema", "A new response property; well-behaved clients ignore unknown fields."),
    "response-property-became-optional": (BREAKING, "response schema", "A response property is no longer guaranteed (removed from required)."),
    "response-property-became-required": (SAFE, "response schema", "A response property is now always present."),
    "response-enum-value-added": (POSSIBLY, "response schema", "The response may contain a value clients have never seen (enum widened)."),
    "response-enum-value-removed": (SAFE, "response schema", "A response value will no longer be sent (enum narrowed)."),
    "response-format-changed": (POSSIBLY, "response schema", "A response value's format changed; client parsing may fail."),
    "response-constraint-relaxed": (POSSIBLY, "response schema", "A response value can be longer/larger/differently shaped than before."),
    "response-constraint-tightened": (SAFE, "response schema", "A response value is now more constrained."),
    "response-became-nullable": (BREAKING, "response schema", "A response value may now be null; clients that do not expect null will break."),
    "response-became-non-nullable": (SAFE, "response schema", "A response value is no longer null."),
    "response-variant-added": (POSSIBLY, "response schema", "A new oneOf/anyOf alternative in a response; clients may not handle it."),
    "response-variant-removed": (SAFE, "response schema", "A oneOf/anyOf alternative was removed from a response."),
    # responses
    "response-status-removed": (BREAKING, "responses", "A success (non-error) response status was removed; clients expecting it will break."),
    "response-success-status-added": (POSSIBLY, "responses", "A new success status (e.g. 202); clients may not handle it."),
    "response-error-status-added": (SAFE, "responses", "A new documented error status."),
    "response-error-status-removed": (SAFE, "responses", "An error status is no longer documented."),
    "response-media-type-removed": (BREAKING, "responses", "A response content type is no longer returned."),
    "response-media-type-added": (SAFE, "responses", "A new response content type."),
    "response-header-removed": (POSSIBLY, "responses", "A response header was removed; clients reading it may break."),
    "response-header-added": (SAFE, "responses", "A new response header."),
    # security
    "security-added": (BREAKING, "security", "Authentication is now required where it was not."),
    "security-changed": (BREAKING, "security", "A way of authenticating that used to work is no longer accepted (scheme or scopes changed)."),
    "security-scheme-changed": (BREAKING, "security", "A security scheme definition changed (type, header name, location, scheme or token URL)."),
    "security-removed": (SAFE, "security", "Authentication is no longer required (not breaking for clients; review it for security)."),
    "security-relaxed": (SAFE, "security", "New ways to authenticate were added or fewer scopes are required; old credentials still work."),
    # docs
    "docs-changed": (SAFE, "docs", "Only documentation changed (summary, description, title, examples, tags)."),
}


def severity_of(rule):
    return RULES[rule][0]
