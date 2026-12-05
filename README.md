# openapi-diff

Breaking-change detector for OpenAPI 3.0 and 3.1. Give it the old spec and the new spec (YAML or JSON) and it lists every change, rated **breaking**, **potentially breaking** or **non-breaking** for existing clients, with a JSON pointer into both files. It exits non-zero in CI when a change crosses the threshold you set.

The rules are direction-aware. A change in a request is judged from the client that sends it; a change in a response from the client that reads it. Adding an enum value is safe in a request and risky in a response. Removing a property is a nuisance in a request and a break in a response. Tightening `maxLength` breaks requests; loosening it breaks responses.

> Not to be confused with the npm package or the Java tool of similar names. This is a separate, small Python project. The PyPI distribution name is `openapi-diff-chasebuilds` (not published); the command is `openapi-diff`.

![Overview of the HTML report](docs/overview.png)

## Quickstart

```bash
pip install -e ".[dev]"            # Python 3.11+, PyYAML is the only runtime dependency
openapi-diff examples/old.yaml examples/new.yaml
openapi-diff examples/old.yaml examples/new.yaml -f markdown -o CHANGELOG-api.md
openapi-diff examples/old.yaml examples/new.yaml -f sarif -o api.sarif --html report.html
openapi-diff examples/old.yaml examples/new.yaml --ignore examples/openapi-diff-ignore.toml --fail-on potentially-breaking
openapi-diff rules                  # the rule catalog (also -f markdown, -f json)
```

The example pair is a fictional lending-library API (`api.example.com`, `sandbox.example.test`). It moves from OpenAPI 3.0.3 to 3.1.0, so it also shows that `nullable: true` and `type: [integer, "null"]` compare as equal.

Sample outputs from that pair: [Markdown changelog](docs/example-changelog.md), [SARIF](docs/example.sarif), [HTML report](docs/example-report.html).

## Options and exit codes

| Option | Meaning |
|---|---|
| `-f, --format` | `text` (default), `markdown`, `json`, `sarif`, `html` |
| `-o, --output FILE` | write the report to a file instead of stdout |
| `--html FILE` | also write the HTML report |
| `--fail-on LEVEL` | `breaking` (default), `potentially-breaking`, `non-breaking`, `never` |
| `--ignore FILE` | TOML waiver file, see below |
| `--root DIR` | folder that file `$ref`s may not leave (default: each spec's own folder) |

| Exit code | When |
|---:|---|
| 0 | no active (non-waived) finding at or above `--fail-on` |
| 1 | at least one such finding |
| 2 | usage or input error: bad arguments, unreadable or invalid file, not OpenAPI 3.0/3.1, bad or escaping `$ref`, bad waiver file |

## Inputs and `$ref` handling

- JSON or YAML, read with PyYAML's safe loader. More than 1000 YAML aliases is refused (alias bombs). YAML 1.1 quirks are undone: `200:` keys become `"200"`, dates become strings.
- Every `$ref` is resolved once up front, so a bad ref fails the run even in a part of the spec that did not change. Comparison then follows refs lazily, which keeps recursive schemas (a `Node` with `children: [Node]`) finite.
- Allowed: same-file pointers (`#/components/schemas/Book`) and relative file refs (`schemas/common.yaml#/Money`), resolved against the referencing file's folder.
- Refused: `http(s)://` and any other URL scheme, `//host` and `\\host\share` paths, absolute paths, drive-relative paths like `C:x.yaml`, and anything that leaves the root after `..` is collapsed or a symlink is followed. A pure ref cycle (`A -> B -> A`) is an error.
- Containment is checked lexically on both path flavors (Windows paths compare case-insensitively and must share the drive or UNC share) and again on the resolved on-disk path. The tests run the same cases through `PureWindowsPath` and `PurePosixPath` and also escape on disk with `../`.

## Findings

Each finding has a rule id, a severity, a side (`request` or `response` for schema rules), the operation it affects, a plain-English explanation, and a JSON pointer into the old and the new spec. Pointers follow `$ref`s to where the schema is defined, so a change to a shared component shows its component path; a pointer into another file reads `schemas/common.yaml#/Money/properties/amount`. A shared component used by three operations is reported once per operation, and once per side if it is used in both requests and responses.

Paths are matched by template, so `/books/{id}` and `/books/{bookId}` are the same path and the path parameter is matched by position. Header names compare case-insensitively, and `Accept`, `Content-Type` and `Authorization` header parameters are skipped, as the OpenAPI spec says they are ignored. On the request side `readOnly` properties are skipped; on the response side `writeOnly` ones are.

## Waivers (ignore file)

```toml
[[waive]]
rule = "property-removed"          # a rule id, or "*"
context = "GET /books*"            # optional glob on the operation
pointer = "/components/schemas/Book/properties/isbn10"   # optional glob, matched against old or new pointer
reason = "isbn10 was never populated; removal announced in the 1.9 release notes"   # required
expires = 2027-06-30               # required
```

A waived finding stays in every report, marked with its reason (as a SARIF suppression), and never fails CI. After `expires` the waiver stops applying and the run prints a warning, so it cannot outlive its reason. A waiver that matches nothing also produces a warning. Missing reason or expiry, unknown rule ids and unknown keys are usage errors (exit 2).

## Outputs

- **text**: one block per finding, worst first.
- **markdown**: a changelog grouped by severity, then by operation.
- **json**: summary counts plus every finding, with a stable `fingerprint`.
- **sarif**: SARIF 2.1.0 with the full rule catalog in `tool.driver.rules`, `error`/`warning`/`note` levels, a `partialFingerprints` entry per result, and a best-effort line number found by walking the YAML node tree to the pointer.
- **html**: a single self-contained page (no external fonts, scripts or images), frosted-glass style, light and dark themes (`?theme=dark` forces dark). Views: overview, filterable findings, rule catalog, inputs.

| Light | Dark |
|---|---|
| ![Findings view](docs/findings.png) | ![Overview, dark theme](docs/overview-dark.png) |

## Rules catalog

Generated with `openapi-diff rules -f markdown`. Where the request and response columns differ, the rule is direction-aware.

### paths

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `path-removed` | Path removed | breaking | breaking | Every client calling this path gets a 404. |
| `path-added` | Path added | non-breaking | non-breaking | New surface; existing clients are unaffected. |
| `operation-removed` | Operation removed | breaking | breaking | Clients calling this method get 404 or 405. |
| `operation-added` | Operation added | non-breaking | non-breaking | New surface; existing clients are unaffected. |
| `operation-id-changed` | operationId changed or removed | potentially-breaking | potentially-breaking | Generated SDKs name methods after operationId, so regenerating renames the method. |
| `operation-deprecated` | Operation marked deprecated | non-breaking | non-breaking | A warning, not a change in behavior. |

### parameters

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `param-removed` | Parameter removed | potentially-breaking | potentially-breaking | Clients still send it; the server may ignore it or reject the request. |
| `param-added-required` | Required parameter added | breaking | breaking | Existing clients do not send it, so their requests fail validation. |
| `param-added-optional` | Optional parameter added | non-breaking | non-breaking | Existing clients keep working. |
| `param-became-required` | Parameter became required | breaking | breaking | Clients that omitted it now fail validation. |
| `param-became-optional` | Parameter became optional | non-breaking | non-breaking | Clients that send it keep working. |
| `param-location-changed` | Parameter moved (for example query to header) | breaking | breaking | Clients send the value in the old place, where the server no longer reads it. |
| `param-style-changed` | Parameter style or explode changed | potentially-breaking | potentially-breaking | The wire format of arrays and objects changes, so existing serializers may not match. |

### request-body

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `request-body-added-required` | Required request body added | breaking | breaking | Existing clients send no body. |
| `request-body-added-optional` | Optional request body added | non-breaking | non-breaking | Existing clients keep working. |
| `request-body-removed` | Request body removed | potentially-breaking | potentially-breaking | Clients still send a body the server ignores. |
| `request-body-became-required` | Request body became required | breaking | breaking | Clients that sent no body now fail. |
| `request-body-became-optional` | Request body became optional | non-breaking | non-breaking | Clients that send it keep working. |
| `request-media-type-removed` | Request media type removed | breaking | breaking | Clients sending that content type get 415. |
| `request-media-type-added` | Request media type added | non-breaking | non-breaking | New option for clients. |

### responses

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `response-success-status-removed` | Success (2xx) response removed | breaking | breaking | Clients that handled that status now see a different one. |
| `response-error-status-removed` | Non-success response removed | potentially-breaking | potentially-breaking | Error handlers for that status stop firing; usually harmless. |
| `response-success-status-added` | Success (2xx) response added | potentially-breaking | potentially-breaking | Clients that only expect the old success code may treat the new one as an error. |
| `response-error-status-added` | Non-success response added | non-breaking | non-breaking | Documents an error the server could already return. |
| `response-media-type-removed` | Response media type removed | breaking | breaking | Clients asking for that content type get 406 or an unexpected format. |
| `response-media-type-added` | Response media type added | non-breaking | non-breaking | New option for clients. |
| `response-header-removed` | Response header removed | potentially-breaking | potentially-breaking | Clients reading the header get nothing. |

### schemas

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `type-changed` | Type changed | breaking | breaking | Values of the old type no longer validate or parse. |
| `type-widened` | Type widened (for example integer to number) | non-breaking | breaking | Requests: more values accepted. Responses: clients may receive values their parser rejects. |
| `type-narrowed` | Type narrowed | breaking | non-breaking | Requests: values clients send may now be rejected. Responses: fewer shapes to handle. |
| `nullable-added` | null now allowed | non-breaking | breaking | Requests: more values accepted. Responses: clients may crash on null. |
| `nullable-removed` | null no longer allowed | breaking | non-breaking | Requests: clients sending null are rejected. Responses: fewer shapes to handle. |
| `property-removed` | Property removed | potentially-breaking | breaking | Requests: clients still send it, which fails if additional properties are closed. Responses: clients reading it get nothing. |
| `property-added` | Optional property added | non-breaking | non-breaking | Clients can ignore it. |
| `request-property-added-required` | Required property added to a request | breaking | non-breaking | Existing clients do not send it. |
| `required-added` | Property became required | breaking | non-breaking | Requests: clients that omitted it fail. Responses: a stronger guarantee. |
| `required-removed` | Property became optional | non-breaking | breaking | Requests: looser. Responses: clients may read a field that is now missing. |
| `enum-value-added` | Enum value added | non-breaking | potentially-breaking | Requests: more values accepted. Responses: exhaustive switches in clients may miss the new value. |
| `enum-value-removed` | Enum value removed | breaking | non-breaking | Requests: clients sending it are rejected. Responses: fewer values to handle. |
| `enum-added` | Enum restriction added | breaking | non-breaking | Requests: values outside the list are now rejected. Responses: fewer values to handle. |
| `enum-removed` | Enum restriction removed | non-breaking | potentially-breaking | Requests: looser. Responses: clients may receive values outside the old list. |
| `format-added` | Format added | potentially-breaking | non-breaking | Requests: the server may start validating the format. Responses: a hint for clients. |
| `format-removed` | Format removed | non-breaking | potentially-breaking | Requests: looser. Responses: clients relying on the format may get other strings. |
| `format-changed` | Format changed | breaking | breaking | Values in the old format no longer match. |
| `constraint-tightened` | Constraint tightened (min, max, length, pattern, items) | breaking | non-breaking | Requests: values clients send may now be rejected. Responses: fewer values to handle. |
| `constraint-loosened` | Constraint loosened | non-breaking | breaking | Requests: more values accepted. Responses: clients may receive values they reject. |
| `constraint-changed` | Constraint changed in a way that is neither tighter nor looser | potentially-breaking | potentially-breaking | A pattern or multipleOf change can accept and reject different values at once. |
| `additional-properties-restricted` | Additional properties restricted | breaking | non-breaking | Requests: clients sending extra fields are rejected. Responses: no effect on clients. |
| `additional-properties-allowed` | Additional properties allowed | non-breaking | potentially-breaking | Requests: looser. Responses: strict clients may reject unknown fields. |
| `composition-variant-added` | oneOf/anyOf variant added | non-breaking | potentially-breaking | Requests: more shapes accepted. Responses: clients may not handle the new shape. |
| `composition-variant-removed` | oneOf/anyOf variant removed | breaking | non-breaking | Requests: clients sending that shape are rejected. Responses: fewer shapes. |
| `allof-member-added` | allOf member added | breaking | non-breaking | Requests: extra constraints apply. Responses: more guaranteed content. |
| `allof-member-removed` | allOf member removed | non-breaking | breaking | Requests: fewer constraints. Responses: content clients relied on may be gone. |
| `composition-changed` | Composition keyword added or removed | potentially-breaking | potentially-breaking | Switching a schema to or from oneOf/anyOf/allOf changes its shape in ways this tool does not model. |
| `default-changed` | Default value changed | potentially-breaking | non-breaking | Requests: clients that omit the field get different behavior. |

### security

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `security-added` | Authentication now required | breaking | breaking | Unauthenticated clients are rejected. |
| `security-removed` | Authentication no longer required | non-breaking | non-breaking | Authenticated clients keep working. |
| `security-alternative-removed` | Security alternative removed | breaking | breaking | Clients authenticating that way are rejected. |
| `security-alternative-added` | Security alternative added | non-breaking | non-breaking | New way to authenticate. |
| `security-scope-added` | OAuth scope added to a requirement | breaking | breaking | Tokens issued with the old scopes are rejected. |
| `security-scope-removed` | OAuth scope removed from a requirement | non-breaking | non-breaking | Old tokens still have enough scopes. |
| `security-scheme-removed` | Security scheme removed | potentially-breaking | potentially-breaking | Operations that used it change; see the per-operation findings. |
| `security-scheme-added` | Security scheme added | non-breaking | non-breaking | Declaration only. |
| `security-scheme-changed` | Security scheme changed (type, location, name, flows) | breaking | breaking | Clients send credentials the old way. |

### servers

| Rule | What | Request side | Response side | Why |
|---|---|---|---|---|
| `server-removed` | Server removed | potentially-breaking | potentially-breaking | Clients pointed at that base URL stop working. |
| `server-added` | Server added | non-breaking | non-breaking | New base URL; existing clients are unaffected. |

## Evaluation

`python -m openapi_diff.evaluation --bases 30 --seed 7 --out eval` builds 30 synthetic base specs (fictional resources such as `kites` or `parcels`, randomized fields, enums and limits) and applies 47 mutations to each, 1410 spec pairs in all:

- **35 labeled mutations** with a known expected rule, for example "remove a response property" (expect `property-removed`) or "close additionalProperties on a request body" (expect `additional-properties-restricted`).
- **8 safe refactors** where no finding is expected: reorder keys, add descriptions, inline a `$ref`, extract an inline schema, rename a path parameter, migrate 3.0 to 3.1 with equivalent schemas, change header-name case, move a schema to an external file.
- **4 hard cases** that hit known limits, kept in on purpose so the numbers are not a tautology.

Scoring is per case on the set of rule ids reported. A rule id that was expected and reported is a true positive; expected but missing is a false negative; reported but neither expected nor an accepted side effect (for example `response-success-status-added` when a 200 becomes a 206) is a false positive. Rule class is the rule's category; "not-modeled" is an expected change that has no rule at all. The CI-gate table asks the question CI cares about: should this pair fail the build?

Seed 7, 30 synthetic base specs x 47 mutations = 1410 cases.

| Rule class | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| not-modeled | 0 | 0 | 30 | n/a | 0.0% |
| parameters | 120 | 0 | 0 | 100.0% | 100.0% |
| paths | 120 | 0 | 0 | 100.0% | 100.0% |
| request-body | 60 | 0 | 0 | 100.0% | 100.0% |
| responses | 90 | 0 | 0 | 100.0% | 100.0% |
| schemas | 510 | 150 | 30 | 77.3% | 94.4% |
| security | 120 | 0 | 0 | 100.0% | 100.0% |
| servers | 30 | 0 | 0 | 100.0% | 100.0% |

| CI gate (fail on breaking) | TP | FP | FN | TN | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| all cases | 630 | 30 | 60 | 690 | 95.5% | 91.3% |


Every labeled and safe case matched exactly. All errors come from the four hard cases:

| Hard case | What happens | Effect |
|---|---|---|
| allOf refactor with the same fields | `allOf` is compared member by member, not merged, so the fields look removed | schemas FP (`composition-changed`, `property-removed`, `type-widened`); CI gate FP |
| discriminator mapping changed | no discriminator rule | not-modeled FN; CI gate FN |
| inline oneOf variants reordered | inline variants are matched by position | schemas FP (`composition-variant-added` and `-removed`), not breaking in a response |
| 3.1 `$ref` with a sibling `maxLength` | siblings next to `$ref` are ignored | schemas FN; CI gate FN |

**Read these numbers with care.** One author wrote the generator, the mutation labels, the expected rule for each mutation, and the rules themselves. A perfect score on the labeled and safe cases shows the tool agrees with its own author on specs shaped like the generator's output. It says nothing about recall on real-world API changes, which are messier. The specs are synthetic and fictional; no real company API was used. Full per-mutation results: [eval/results.md](eval/results.md), [eval/results.json](eval/results.json).

## Limits

- `allOf`, `oneOf` and `anyOf` are compared structurally: members are matched by `$ref` name, then by position among inline members. Moving a property between `allOf` members, or wrapping a schema in `allOf`, reports removals and additions instead of "no change". Reordering inline variants reports added and removed variants.
- `discriminator`, `not`, `if`/`then`/`else`, `prefixItems`, `patternProperties`, `dependentSchemas`, `unevaluatedProperties` and `contentEncoding` are not compared.
- In 3.1 Schema Objects, keywords next to `$ref` also apply. This tool follows the `$ref` and ignores the siblings (the 3.0 behavior).
- `$ref` to a URL is refused, not fetched. `$id`/`$anchor`-based refs are not supported.
- Only top-level `servers` are compared; path- and operation-level `servers`, `callbacks`, `webhooks`, `links` and `examples` are not.
- Response headers are compared for removal and schema changes, not for `required`.
- Format changes are judged by name only. Whether a server validates `format` is up to the server, so `format-added` on a request is "potentially breaking".
- Severity is a default for a typical client. Strict clients that reject unknown fields, or servers that ignore extra fields, shift some findings up or down; waive or re-rate those per project.
- Swagger 2.0 is refused. Convert it first.
- Duplicate YAML keys are not detected (PyYAML keeps the last one).

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest -q
python -m openapi_diff.evaluation --bases 30 --seed 7 --out eval
```

CI runs ruff and pytest on Ubuntu and Windows with Python 3.11 and 3.14.

## References

- OpenAPI Specification 3.1.0: https://spec.openapis.org/oas/v3.1.0.html (parameter style defaults, ignored header names, Reference Object vs Schema Object `$ref` siblings)
- OpenAPI Specification 3.0.3: https://spec.openapis.org/oas/v3.0.3.html (`nullable`, `readOnly`/`writeOnly`, Reference Object)

## Related projects

- [sbom-diff](https://github.com/chasebuilds/sbom-diff): SBOM comparison
- [doc-diff](https://github.com/chasebuilds/doc-diff): document comparison

## License

MIT, see [LICENSE](LICENSE).
