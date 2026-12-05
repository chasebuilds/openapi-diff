# API changelog: Lantern Library API

`examples/old.yaml` (1.4.0, OpenAPI 3.0.3) to `examples/new.yaml` (2.0.0, OpenAPI 3.1.0)

| Breaking | Potentially breaking | Non-breaking | Waived |
|---:|---:|---:|---:|
| 13 | 6 | 15 | 2 |

## Breaking (13)

### `DELETE /books/{id}`

- **operation-removed**: Operation DELETE /books/{id} was removed. <sub>`/paths/~1books~1{id}/delete`</sub>
### `GET /books`

- **constraint-tightened**: query parameter 'limit': maximum tightened from <= 100 to <= 50. <sub>`/paths/~1books/get/parameters/1/schema`</sub>
- **enum-value-removed**: query parameter 'genre': enum values removed: "science". <sub>`/paths/~1books/get/parameters/0/schema`</sub>
- **nullable-added**: response 200 [application/json][].pages: null is now allowed. <sub>`/components/schemas/Book/properties/pages`</sub>
- **param-location-changed**: Parameter 'X-Trace-Id' moved from header to query. <sub>`/paths/~1books/get/parameters/2`</sub>
### `GET /books/{bookId}`

- **nullable-added**: response 200 [application/json].pages: null is now allowed. <sub>`/components/schemas/Book/properties/pages`</sub>
### `POST /books`

- **constraint-tightened**: request body [application/json].title: maxLength lowered from 200 to 120. <sub>`/components/schemas/BookInput/properties/title`</sub>
- **nullable-added**: response 201 [application/json].pages: null is now allowed. <sub>`/components/schemas/Book/properties/pages`</sub>
- **property-removed**: response 201 [application/json]: property 'isbn10' was removed. <sub>`/components/schemas/Book/properties`</sub>
- **request-media-type-removed**: Request media type application/xml was removed. <sub>`/paths/~1books/post/requestBody/content/application~1xml`</sub>
- **request-property-added-required**: request body [application/json]: required property 'language' was added. <sub>`/components/schemas/BookInput/properties/language`</sub>
### `POST /loans`

- **constraint-tightened**: request body [application/json].days: maximum tightened from <= 28 to <= 21. <sub>`/paths/~1loans/post/requestBody/content/application~1json/schema/properties/days`</sub>
- **request-property-added-required**: request body [application/json]: required property 'memberId' was added. <sub>`/paths/~1loans/post/requestBody/content/application~1json/schema/properties/memberId`</sub>

## Potentially breaking (6)

### `GET /books`

- **enum-value-added**: response 200 [application/json][].status: enum values added: "lost". <sub>`/components/schemas/Book/properties/status`</sub>
### `GET /books/{bookId}`

- **enum-value-added**: response 200 [application/json].status: enum values added: "lost". <sub>`/components/schemas/Book/properties/status`</sub>
- **response-header-removed**: Response 200 header ETag was removed. <sub>`/paths/~1books~1{id}/get/responses/200/headers/ETag`</sub>
### `POST /books`

- **enum-value-added**: response 201 [application/json].status: enum values added: "lost". <sub>`/components/schemas/Book/properties/status`</sub>
- **operation-id-changed**: operationId changed from 'createBook' to 'addBook'. <sub>`/paths/~1books/post/operationId`</sub>
### `servers`

- **server-removed**: Server https://api.example.com/v1 was removed. <sub>`/servers/0`</sub>

## Non-breaking (15)

### `/members/{memberId}/holds`

- **path-added**: Path /members/{memberId}/holds was added. <sub>`/paths/~1members~1{memberId}~1holds`</sub>
### `GET /books`

- **param-added-optional**: Optional query parameter 'sort' was added. <sub>`/paths/~1books/get/parameters/3`</sub>
- **property-added**: response 200 [application/json][]: property 'subtitle' was added. <sub>`/components/schemas/Book/properties/subtitle`</sub>
- **security-alternative-added**: Security alternative oauth was added. <sub>`/security`</sub>
### `GET /books/{bookId}`

- **property-added**: response 200 [application/json]: property 'subtitle' was added. <sub>`/components/schemas/Book/properties/subtitle`</sub>
- **security-alternative-added**: Security alternative oauth was added. <sub>`/security`</sub>
### `GET /members/{memberId}/fines`

- **operation-deprecated**: Operation is now deprecated. <sub>`/paths/~1members~1{memberId}~1fines/get/deprecated`</sub>
- **security-alternative-added**: Security alternative oauth was added. <sub>`/security`</sub>
### `POST /books`

- **property-added**: response 201 [application/json]: property 'subtitle' was added. <sub>`/components/schemas/Book/properties/subtitle`</sub>
- **response-error-status-added**: Response 409 was added. <sub>`/paths/~1books/post/responses/409`</sub>
- **security-alternative-added**: Security alternative oauth was added. <sub>`/security`</sub>
### `POST /loans`

- **constraint-loosened**: request body [application/json].note: maxLength raised from 500 to 1000. <sub>`/paths/~1loans/post/requestBody/content/application~1json/schema/properties/note`</sub>
- **security-alternative-added**: Security alternative oauth was added. <sub>`/security`</sub>
### `components.securitySchemes`

- **security-scheme-added**: Security scheme 'oauth' was added. <sub>`/components/securitySchemes/oauth`</sub>
### `servers`

- **server-added**: Server https://api.example.com/v2 was added. <sub>`/servers/0`</sub>

## Waived (2)

- **property-removed** `GET /books`: response 200 [application/json][]: property 'isbn10' was removed. Reason: isbn10 was never populated in production; removal announced in the 1.9 release notes (until 2027-06-30)
- **property-removed** `GET /books/{bookId}`: response 200 [application/json]: property 'isbn10' was removed. Reason: isbn10 was never populated in production; removal announced in the 1.9 release notes (until 2027-06-30)
