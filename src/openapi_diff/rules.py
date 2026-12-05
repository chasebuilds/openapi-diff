"""Rule catalog: every finding the diff engine can emit, with its default severity.

Schema rules are direction-aware: the same change can break a client when it is in a
request (the client sends it) and be safe in a response (the client reads it), or the
other way round. Those rules carry one severity per side.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    BREAKING = "breaking"
    POTENTIALLY_BREAKING = "potentially-breaking"
    NON_BREAKING = "non-breaking"

    @property
    def rank(self) -> int:
        return {"breaking": 3, "potentially-breaking": 2, "non-breaking": 1}[self.value]


B, P, N = Severity.BREAKING, Severity.POTENTIALLY_BREAKING, Severity.NON_BREAKING


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    title: str
    request: Severity
    response: Severity
    why: str

    @property
    def directional(self) -> bool:
        return self.request != self.response

    def severity(self, side: str | None) -> Severity:
        return self.response if side == "response" else self.request


def _r(id_, category, title, sev, why, response=None):
    return Rule(id_, category, title, sev, response or sev, why)


_RULES = [
    # Paths and operations
    _r("path-removed", "paths", "Path removed", B, "Every client calling this path gets a 404."),
    _r("path-added", "paths", "Path added", N, "New surface; existing clients are unaffected."),
    _r("operation-removed", "paths", "Operation removed", B, "Clients calling this method get 404 or 405."),
    _r("operation-added", "paths", "Operation added", N, "New surface; existing clients are unaffected."),
    _r("operation-id-changed", "paths", "operationId changed or removed", P,
       "Generated SDKs name methods after operationId, so regenerating renames the method."),
    _r("operation-deprecated", "paths", "Operation marked deprecated", N, "A warning, not a change in behavior."),
    # Parameters
    _r("param-removed", "parameters", "Parameter removed", P,
       "Clients still send it; the server may ignore it or reject the request."),
    _r("param-added-required", "parameters", "Required parameter added", B,
       "Existing clients do not send it, so their requests fail validation."),
    _r("param-added-optional", "parameters", "Optional parameter added", N, "Existing clients keep working."),
    _r("param-became-required", "parameters", "Parameter became required", B,
       "Clients that omitted it now fail validation."),
    _r("param-became-optional", "parameters", "Parameter became optional", N, "Clients that send it keep working."),
    _r("param-location-changed", "parameters", "Parameter moved (for example query to header)", B,
       "Clients send the value in the old place, where the server no longer reads it."),
    _r("param-style-changed", "parameters", "Parameter style or explode changed", P,
       "The wire format of arrays and objects changes, so existing serializers may not match."),
    # Request bodies
    _r("request-body-added-required", "request-body", "Required request body added", B,
       "Existing clients send no body."),
    _r("request-body-added-optional", "request-body", "Optional request body added", N, "Existing clients keep working."),
    _r("request-body-removed", "request-body", "Request body removed", P, "Clients still send a body the server ignores."),
    _r("request-body-became-required", "request-body", "Request body became required", B,
       "Clients that sent no body now fail."),
    _r("request-body-became-optional", "request-body", "Request body became optional", N, "Clients that send it keep working."),
    _r("request-media-type-removed", "request-body", "Request media type removed", B,
       "Clients sending that content type get 415."),
    _r("request-media-type-added", "request-body", "Request media type added", N, "New option for clients."),
    # Responses
    _r("response-success-status-removed", "responses", "Success (2xx) response removed", B,
       "Clients that handled that status now see a different one."),
    _r("response-error-status-removed", "responses", "Non-success response removed", P,
       "Error handlers for that status stop firing; usually harmless."),
    _r("response-success-status-added", "responses", "Success (2xx) response added", P,
       "Clients that only expect the old success code may treat the new one as an error."),
    _r("response-error-status-added", "responses", "Non-success response added", N,
       "Documents an error the server could already return."),
    _r("response-media-type-removed", "responses", "Response media type removed", B,
       "Clients asking for that content type get 406 or an unexpected format."),
    _r("response-media-type-added", "responses", "Response media type added", N, "New option for clients."),
    _r("response-header-removed", "responses", "Response header removed", P, "Clients reading the header get nothing."),
    # Schemas (direction-aware)
    _r("type-changed", "schemas", "Type changed", B, "Values of the old type no longer validate or parse."),
    _r("type-widened", "schemas", "Type widened (for example integer to number)", N,
       "Requests: more values accepted. Responses: clients may receive values their parser rejects.", response=B),
    _r("type-narrowed", "schemas", "Type narrowed", B,
       "Requests: values clients send may now be rejected. Responses: fewer shapes to handle.", response=N),
    _r("nullable-added", "schemas", "null now allowed", N,
       "Requests: more values accepted. Responses: clients may crash on null.", response=B),
    _r("nullable-removed", "schemas", "null no longer allowed", B,
       "Requests: clients sending null are rejected. Responses: fewer shapes to handle.", response=N),
    _r("property-removed", "schemas", "Property removed", P,
       "Requests: clients still send it, which fails if additional properties are closed. "
       "Responses: clients reading it get nothing.", response=B),
    _r("property-added", "schemas", "Optional property added", N, "Clients can ignore it."),
    _r("request-property-added-required", "schemas", "Required property added to a request", B,
       "Existing clients do not send it.", response=N),
    _r("required-added", "schemas", "Property became required", B,
       "Requests: clients that omitted it fail. Responses: a stronger guarantee.", response=N),
    _r("required-removed", "schemas", "Property became optional", N,
       "Requests: looser. Responses: clients may read a field that is now missing.", response=B),
    _r("enum-value-added", "schemas", "Enum value added", N,
       "Requests: more values accepted. Responses: exhaustive switches in clients may miss the new value.",
       response=P),
    _r("enum-value-removed", "schemas", "Enum value removed", B,
       "Requests: clients sending it are rejected. Responses: fewer values to handle.", response=N),
    _r("enum-added", "schemas", "Enum restriction added", B,
       "Requests: values outside the list are now rejected. Responses: fewer values to handle.", response=N),
    _r("enum-removed", "schemas", "Enum restriction removed", N,
       "Requests: looser. Responses: clients may receive values outside the old list.", response=P),
    _r("format-added", "schemas", "Format added", P,
       "Requests: the server may start validating the format. Responses: a hint for clients.", response=N),
    _r("format-removed", "schemas", "Format removed", N,
       "Requests: looser. Responses: clients relying on the format may get other strings.", response=P),
    _r("format-changed", "schemas", "Format changed", B, "Values in the old format no longer match."),
    _r("constraint-tightened", "schemas", "Constraint tightened (min, max, length, pattern, items)", B,
       "Requests: values clients send may now be rejected. Responses: fewer values to handle.", response=N),
    _r("constraint-loosened", "schemas", "Constraint loosened", N,
       "Requests: more values accepted. Responses: clients may receive values they reject.", response=B),
    _r("constraint-changed", "schemas", "Constraint changed in a way that is neither tighter nor looser", P,
       "A pattern or multipleOf change can accept and reject different values at once."),
    _r("additional-properties-restricted", "schemas", "Additional properties restricted", B,
       "Requests: clients sending extra fields are rejected. Responses: no effect on clients.", response=N),
    _r("additional-properties-allowed", "schemas", "Additional properties allowed", N,
       "Requests: looser. Responses: strict clients may reject unknown fields.", response=P),
    _r("composition-variant-added", "schemas", "oneOf/anyOf variant added", N,
       "Requests: more shapes accepted. Responses: clients may not handle the new shape.", response=P),
    _r("composition-variant-removed", "schemas", "oneOf/anyOf variant removed", B,
       "Requests: clients sending that shape are rejected. Responses: fewer shapes.", response=N),
    _r("allof-member-added", "schemas", "allOf member added", B,
       "Requests: extra constraints apply. Responses: more guaranteed content.", response=N),
    _r("allof-member-removed", "schemas", "allOf member removed", N,
       "Requests: fewer constraints. Responses: content clients relied on may be gone.", response=B),
    _r("composition-changed", "schemas", "Composition keyword added or removed", P,
       "Switching a schema to or from oneOf/anyOf/allOf changes its shape in ways this tool does not model."),
    _r("default-changed", "schemas", "Default value changed", P,
       "Requests: clients that omit the field get different behavior.", response=N),
    # Security
    _r("security-added", "security", "Authentication now required", B, "Unauthenticated clients are rejected."),
    _r("security-removed", "security", "Authentication no longer required", N, "Authenticated clients keep working."),
    _r("security-alternative-removed", "security", "Security alternative removed", B,
       "Clients authenticating that way are rejected."),
    _r("security-alternative-added", "security", "Security alternative added", N, "New way to authenticate."),
    _r("security-scope-added", "security", "OAuth scope added to a requirement", B,
       "Tokens issued with the old scopes are rejected."),
    _r("security-scope-removed", "security", "OAuth scope removed from a requirement", N, "Old tokens still have enough scopes."),
    _r("security-scheme-removed", "security", "Security scheme removed", P,
       "Operations that used it change; see the per-operation findings."),
    _r("security-scheme-added", "security", "Security scheme added", N, "Declaration only."),
    _r("security-scheme-changed", "security", "Security scheme changed (type, location, name, flows)", B,
       "Clients send credentials the old way."),
    # Servers
    _r("server-removed", "servers", "Server removed", P, "Clients pointed at that base URL stop working."),
    _r("server-added", "servers", "Server added", N, "New base URL; existing clients are unaffected."),
]

RULES: dict[str, Rule] = {r.id: r for r in _RULES}
CATEGORIES = ["paths", "parameters", "request-body", "responses", "schemas", "security", "servers"]
