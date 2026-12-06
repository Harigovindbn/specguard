"""Hand-written dev pairs for cases the generator does not produce: recursive $refs,
allOf, oneOf, OpenAPI 3.1 type lists, header parameters, 0.x versions, global auth."""

B, P, S = "breaking", "possibly-breaking", "safe"


def L(rule, sev, loc):
    return {"rule": rule, "severity": sev, "location": loc}


CATEGORIES_OLD = """openapi: 3.0.3
info: {title: Catalogue, version: 1.0.0}
paths:
  /categories/{id}:
    get:
      parameters:
        - {name: id, in: path, required: true, schema: {type: string}}
      responses:
        '200':
          description: A category tree
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Category'}
components:
  schemas:
    Category:
      type: object
      required: [id, name]
      properties:
        id: {type: string}
        name: {type: string}
        slug: {type: string}
        parent: {$ref: '#/components/schemas/Category'}
        children:
          type: array
          items: {$ref: '#/components/schemas/Category'}
"""
CATEGORIES_NEW = CATEGORIES_OLD.replace("        slug: {type: string}\n", "").replace("version: 1.0.0", "version: 1.0.1")

ALLOF_OLD = """openapi: 3.0.3
info: {title: Pets, version: 2.0.0}
paths:
  /pets:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/NewPet'}
      responses:
        '201':
          description: Created
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Pet'}
components:
  schemas:
    NewPet:
      type: object
      required: [name]
      properties:
        name: {type: string, maxLength: 50}
        tag: {type: string}
    Pet:
      allOf:
        - $ref: '#/components/schemas/NewPet'
        - type: object
          required: [id]
          properties:
            id: {type: integer, format: int64}
"""
ALLOF_NEW = ALLOF_OLD.replace("required: [name]", "required: [name, species]").replace(
    "        tag: {type: string}\n", "        tag: {type: string}\n        species: {type: string, enum: [dog, cat, bird]}\n")

ONEOF_OLD = """openapi: 3.0.3
info: {title: Payments, version: 1.2.0}
paths:
  /payments/{paymentId}:
    get:
      parameters:
        - {name: paymentId, in: path, required: true, schema: {type: string}}
      responses:
        '200':
          description: A payment
          content:
            application/json:
              schema:
                type: object
                required: [id, method]
                properties:
                  id: {type: string}
                  method:
                    oneOf:
                      - $ref: '#/components/schemas/Card'
                      - $ref: '#/components/schemas/BankTransfer'
components:
  schemas:
    Card:
      type: object
      properties:
        last4: {type: string, pattern: '^[0-9]{4}$'}
        brand: {type: string}
    BankTransfer:
      type: object
      properties:
        iban_last4: {type: string}
"""
ONEOF_NEW = ONEOF_OLD.replace("""                      - $ref: '#/components/schemas/BankTransfer'
""", """                      - $ref: '#/components/schemas/BankTransfer'
                      - $ref: '#/components/schemas/Wallet'
""") + """    Wallet:
      type: object
      properties:
        provider: {type: string, enum: [apple_pay, google_pay]}
"""

OAS31_OLD = """openapi: 3.1.0
info: {title: Notes, version: 0.3.0}
paths:
  /notes:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [text]
              properties:
                text: {type: string}
                colour: {type: [string, 'null']}
      responses:
        '201': {description: Created}
"""
OAS31_NEW = OAS31_OLD.replace("colour: {type: [string, 'null']}", "colour: {type: string}").replace("version: 0.3.0", "version: 0.4.0")
OAS31_NEW_PATCH = OAS31_OLD.replace("colour: {type: [string, 'null']}", "colour: {type: string}").replace("version: 0.3.0", "version: 0.3.1")

GLOBAL_AUTH_OLD = """openapi: 3.0.3
info: {title: Weather, version: 1.0.0}
paths:
  /forecast:
    get:
      parameters:
        - {name: city, in: query, required: true, schema: {type: string}}
      responses:
        '200': {description: Forecast}
  /status:
    get:
      security: []
      responses:
        '200': {description: OK}
components:
  securitySchemes:
    key: {type: apiKey, in: query, name: appid}
"""
GLOBAL_AUTH_NEW = GLOBAL_AUTH_OLD.replace("components:", "security:\n  - key: []\ncomponents:")

HEADER_OLD = """{
  "openapi": "3.0.3",
  "info": {"title": "Uploads", "version": "4.1.0"},
  "paths": {
    "/files": {
      "post": {
        "parameters": [
          {"name": "X-Client-Version", "in": "header", "schema": {"type": "string"}},
          {"name": "overwrite", "in": "query", "schema": {"type": "boolean", "default": false}}
        ],
        "requestBody": {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}},
        "responses": {"201": {"description": "Stored"}, "413": {"description": "Too large"}}
      }
    }
  }
}
"""
HEADER_NEW = HEADER_OLD.replace('{"name": "X-Client-Version", "in": "header", "schema"', '{"name": "x-client-version", "in": "header", "required": true, "schema"').replace(
    '"default": false', '"default": true')

DELETE_OLD = """openapi: 3.0.3
info: {title: Sessions, version: 1.1.0}
paths:
  /sessions/{sessionId}:
    delete:
      parameters:
        - {name: sessionId, in: path, required: true, schema: {type: string}}
      responses:
        '200':
          description: Deleted session
          content:
            application/json:
              schema:
                type: object
                properties:
                  deleted: {type: boolean}
"""
DELETE_NEW = DELETE_OLD.split("        '200':")[0] + "        '204': {description: Deleted}\n"

RENAME_OLD = """openapi: 3.0.3
info: {title: Invoices, version: 1.0.0}
paths:
  /invoices/{invoiceNo}:
    get:
      operationId: getInvoice
      parameters:
        - {name: invoiceNo, in: path, required: true, schema: {type: integer}}
      responses:
        '200': {description: Invoice}
"""
RENAME_NEW = RENAME_OLD.replace("{invoiceNo}", "{invoiceId}").replace("name: invoiceNo", "name: invoiceId").replace(
    "schema: {type: integer}", "schema: {type: string}")

ENUMS_OLD = """openapi: 3.0.3
info: {title: Rides, version: 1.5.0}
paths:
  /rides:
    get:
      parameters:
        - name: vehicle
          in: query
          schema: {type: string, enum: [sedan, suv, van, bike]}
      responses:
        '200':
          description: Rides
          content:
            application/json:
              schema:
                type: array
                items:
                  type: object
                  properties:
                    state: {type: string, enum: [requested, en_route, completed]}
"""
ENUMS_NEW = ENUMS_OLD.replace("[sedan, suv, van, bike]", "[sedan, suv, van]").replace(
    "[requested, en_route, completed]", "[requested, en_route, completed, cancelled_by_driver]")

DOCS_OLD = """{"openapi": "3.0.3", "info": {"title": "Quotes", "version": "1.0.0", "description": "Daily quotes."},
 "paths": {"/quote": {"get": {"summary": "Get a quote",
   "responses": {"200": {"description": "A quote", "content": {"application/json": {"schema":
     {"type": "object", "properties": {"text": {"type": "string", "description": "The quote", "example": "Hello"}}}}}}}}}}}
"""
DOCS_NEW = DOCS_OLD.replace("Daily quotes.", "Daily inspirational quotes.").replace("Get a quote", "Get today's quote").replace(
    '"example": "Hello"', '"example": "Stay curious"')

NULLABLE_RESP_OLD = """openapi: 3.0.3
info: {title: Profiles, version: 2.2.0}
paths:
  /me:
    get:
      responses:
        '200':
          description: Profile
          content:
            application/json:
              schema:
                type: object
                required: [id, display_name]
                properties:
                  id: {type: string}
                  display_name: {type: string}
                  avatar_url: {type: string, format: uri}
"""
NULLABLE_RESP_NEW = NULLABLE_RESP_OLD.replace("display_name: {type: string}", "display_name: {type: string, nullable: true}").replace(
    "required: [id, display_name]", "required: [id]").replace("version: 2.2.0", "version: 3.0.0")

PAIRS = [
    {"name": "recursive $ref: field removed from a self-referencing schema", "scenario": "patch",
     "old": CATEGORIES_OLD, "new": CATEGORIES_NEW,
     "expected": [L("response-property-removed", B, "GET /categories/{id} response 200 .slug")], "expected_fail": True},
    {"name": "allOf: new required property in a schema used by request and response", "scenario": "same",
     "old": ALLOF_OLD, "new": ALLOF_NEW,
     "expected": [L("request-property-added-required", B, "POST /pets request body .species"),
                  L("response-property-added", S, "POST /pets response 201 .species")], "expected_fail": True},
    {"name": "oneOf: new alternative in a response", "scenario": "same",
     "old": ONEOF_OLD, "new": ONEOF_NEW,
     "expected": [L("response-variant-added", P, "GET /payments/{paymentId} response 200 .method(oneOf:Wallet)")], "expected_fail": False},
    {"name": "OpenAPI 3.1 type list: request value no longer nullable, 0.x minor bump", "scenario": "major",
     "old": OAS31_OLD, "new": OAS31_NEW,
     "expected": [L("request-became-non-nullable", B, "POST /notes request body .colour")], "expected_fail": False},
    {"name": "OpenAPI 3.1 type list: request value no longer nullable, 0.x patch bump", "scenario": "patch",
     "old": OAS31_OLD, "new": OAS31_NEW_PATCH,
     "expected": [L("request-became-non-nullable", B, "POST /notes request body .colour")], "expected_fail": True},
    {"name": "global security added; explicitly public operation unaffected", "scenario": "same",
     "old": GLOBAL_AUTH_OLD, "new": GLOBAL_AUTH_NEW,
     "expected": [L("security-added", B, "GET /forecast security")], "expected_fail": True},
    {"name": "header parameter (case-insensitive) became required; default changed", "scenario": "same", "format": "json",
     "old": HEADER_OLD, "new": HEADER_NEW,
     "expected": [L("request-parameter-became-required", B, "POST /files parameter header.x-client-version"),
                  L("default-changed", P, "POST /files parameter query.overwrite")], "expected_fail": True},
    {"name": "DELETE now returns 204 instead of 200", "scenario": "same",
     "old": DELETE_OLD, "new": DELETE_NEW,
     "expected": [L("response-status-removed", B, "DELETE /sessions/{sessionId} response 200"),
                  L("response-success-status-added", P, "DELETE /sessions/{sessionId} response 204")], "expected_fail": True},
    {"name": "path parameter renamed and its type changed", "scenario": "same",
     "old": RENAME_OLD, "new": RENAME_NEW,
     "expected": [L("path-parameter-renamed", P, "GET /invoices/{invoiceId}"),
                  L("type-changed", B, "GET /invoices/{invoiceId} parameter path.invoiceId")], "expected_fail": True},
    {"name": "query enum narrowed, response enum widened", "scenario": "same",
     "old": ENUMS_OLD, "new": ENUMS_NEW,
     "expected": [L("request-enum-value-removed", B, "GET /rides parameter query.vehicle"),
                  L("response-enum-value-added", P, "GET /rides response 200 [].state")], "expected_fail": True},
    {"name": "docs only: descriptions, summary and example", "scenario": "same", "format": "json",
     "old": DOCS_OLD, "new": DOCS_NEW,
     "expected": [L("docs-changed", S, "info"), L("docs-changed", S, "GET /quote"),
                  L("docs-changed", S, "GET /quote response 200 .text")], "expected_fail": False},
    {"name": "response field may now be null and is optional, with a major bump", "scenario": "major",
     "old": NULLABLE_RESP_OLD, "new": NULLABLE_RESP_NEW,
     "expected": [L("response-property-became-optional", B, "GET /me response 200 .display_name"),
                  L("response-became-nullable", B, "GET /me response 200 .display_name")], "expected_fail": False},
]
