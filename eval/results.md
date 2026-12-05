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

| Mutation | Kind | Cases | Exact match |
|---|---|---:|---:|
| remove path | labeled | 30 | 30 |
| remove operation | labeled | 30 | 30 |
| add path | labeled | 30 | 30 |
| rename operationId | labeled | 30 | 30 |
| add required query param | labeled | 30 | 30 |
| add optional query param | labeled | 30 | 30 |
| param becomes required | labeled | 30 | 30 |
| param moves query to header | labeled | 30 | 30 |
| request enum value removed | labeled | 30 | 30 |
| request maximum tightened | labeled | 30 | 30 |
| request maximum loosened | labeled | 30 | 30 |
| required request property added | labeled | 30 | 30 |
| optional request property added | labeled | 30 | 30 |
| request media type swapped | labeled | 30 | 30 |
| request body becomes optional | labeled | 30 | 30 |
| response property removed | labeled | 30 | 30 |
| response enum value added | labeled | 30 | 30 |
| response type changed | labeled | 30 | 30 |
| response integer widened to number | labeled | 30 | 30 |
| response nullable added | labeled | 30 | 30 |
| response required removed | labeled | 30 | 30 |
| success status code changed | labeled | 30 | 30 |
| error status added | labeled | 30 | 30 |
| response media type removed | labeled | 30 | 30 |
| security alternative replaced | labeled | 30 | 30 |
| security alternative added | labeled | 30 | 30 |
| api key header renamed | labeled | 30 | 30 |
| server removed | labeled | 30 | 30 |
| request additionalProperties closed | labeled | 30 | 30 |
| response oneOf variant added | labeled | 30 | 30 |
| request pattern added | labeled | 30 | 30 |
| response format changed | labeled | 30 | 30 |
| request default changed | labeled | 30 | 30 |
| authentication made optional | labeled | 30 | 30 |
| request property removed | labeled | 30 | 30 |
| reorder paths and keys | safe | 30 | 30 |
| add descriptions and examples | safe | 30 | 30 |
| inline a $ref | safe | 30 | 30 |
| extract inline schema to component | safe | 30 | 30 |
| rename path parameter | safe | 30 | 30 |
| migrate 3.0 to 3.1 with equivalent schemas | safe | 30 | 30 |
| header name case changed | safe | 30 | 30 |
| schema moved to an external file | safe | 30 | 30 |
| allOf refactor with the same fields | hard | 30 | 0 |
| discriminator mapping changed | hard | 30 | 0 |
| inline oneOf variants reordered | hard | 30 | 0 |
| 3.1 $ref sibling tightens maxLength | hard | 30 | 0 |
