"""Build the HELD-OUT set (data/holdout.jsonl.gz). Written AFTER the engine was frozen.

Unlike the dev generator, nothing here is computed from a model of the spec: every
mutation is a hand-written text patch on the YAML of a new API (holdout_apis.py), and
its expected changes are written out by hand, following the rule table in the README
(specguard/rules.py). Pairs combine several patches on one API, add renamed components,
change versions in new styles (v-prefix, pre-release, two-part, non-semver), and are
emitted as YAML (with anchors kept) or JSON.

    python scripts/make_holdout.py
"""

import json
import random
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdout_apis import APIS  # noqa: E402
from yaml_emit import dump  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = 777001
B, P, S = "breaking", "possibly-breaking", "safe"


def L(rule, sev, loc):
    return {"rule": rule, "severity": sev, "location": loc}


def at(sites, suffix, rule, sev):
    out = []
    for base, prefix in sites:
        tail = prefix + suffix
        out.append(L(rule, sev, f"{base} {tail}" if tail else base))
    return out


def R(api, name, patches, labels, kind="change", excl_ops=(), excl_prefixes=(), singles_only=False):
    """A recipe: text patches (old, new, count; count 0 = replace every occurrence) + expected labels."""
    return {"api": api, "name": name, "patches": patches, "labels": labels, "kind": kind,
            "excl_ops": list(excl_ops), "excl_prefixes": list(excl_prefixes), "singles_only": singles_only}


def p1(old, new):
    return (old, new, 1)


def pall(old, new):
    return (old, new, 0)


RECIPES = []

# ----------------------------------------------------------------------------- clinic
PI_REQ = [("POST /patients request body", ""), ("PUT /patients/{patientId} request body", "")]
P_RESP = [("GET /patients response 200", ".items[]"), ("POST /patients response 201", ""),
          ("GET /patients/{patientId} response 200", ""), ("PUT /patients/{patientId} response 200", "")]
AB_REQ = [("POST /patients/{patientId}/appointments request body", "")]
A_RESP = [("GET /patients/{patientId}/appointments response 200", "[]"),
          ("POST /patients/{patientId}/appointments response 201", ""),
          ("GET /appointments/{appointmentId} response 200", "")]
PROBLEM = [(b, "") for b in ("POST /patients response 422", "GET /patients/{patientId} response 404",
                             "PUT /patients/{patientId} response 404", "GET /patients/{patientId}/appointments response 404",
                             "POST /patients/{patientId}/appointments response 422", "GET /appointments/{appointmentId} response 404",
                             "DELETE /appointments/{appointmentId} response 404")]
PATIENT_ID_OPS = ["GET /patients/{patientId}", "PUT /patients/{patientId}",
                  "GET /patients/{patientId}/appointments", "POST /patients/{patientId}/appointments"]
BOOK = "POST /patients/{patientId}/appointments"

RECIPES += [
    R("clinic", "patient phone removed",
      [p1("        phone:\n          type: string\n        insurance_number:", "        insurance_number:")],
      at(PI_REQ, ".phone", "request-property-removed", P) + at(P_RESP, ".phone", "response-property-removed", B)),
    R("clinic", "patient phone becomes required",
      [p1("      required: [given_name, family_name, birth_date]", "      required: [given_name, family_name, birth_date, phone]")],
      at(PI_REQ, ".phone", "request-property-became-required", B) + at(P_RESP, ".phone", "response-property-became-required", S)),
    R("clinic", "shared PageSize parameter maximum lowered",
      [p1("        maximum: 200\n", "        maximum: 100\n")],
      [L("request-constraint-tightened", B, "GET /patients parameter query.page_size"),
       L("request-constraint-tightened", B, "GET /patients/{patientId}/appointments parameter query.page_size")]),
    R("clinic", "shared PageSize default changed",
      [p1("        default: 50\n", "        default: 20\n")],
      [L("default-changed", P, "GET /patients parameter query.page_size"),
       L("default-changed", P, "GET /patients/{patientId}/appointments parameter query.page_size")]),
    R("clinic", "path-level PatientId pattern changed",
      [p1("        pattern: '^P[0-9]{8}$'", "        pattern: '^P[0-9]{10}$'")],
      [L("request-constraint-tightened", B, f"{op} parameter path.patientId") for op in PATIENT_ID_OPS]),
    R("clinic", "Problem.detail removed (shared error responses)",
      [p1("        detail:\n          type: string\n", "")],
      at(PROBLEM, ".detail", "response-property-removed", B)),
    R("clinic", "appointment status enum widened (allOf member)",
      [p1("enum: [booked, checked_in, completed, cancelled, no_show]", "enum: [booked, checked_in, completed, cancelled, no_show, rescheduled]")],
      at(A_RESP, ".status", "response-enum-value-added", P)),
    R("clinic", "duration enum narrowed (integer enum)",
      [p1("enum: [15, 30, 45, 60]", "enum: [15, 30, 60]")],
      at(AB_REQ, ".duration_minutes", "request-enum-value-removed", B) + at(A_RESP, ".duration_minutes", "response-enum-value-removed", S)),
    R("clinic", "visit_type default changed",
      [p1("          default: in_person", "          default: video")],
      at(AB_REQ, ".visit_type", "default-changed", P) + at(A_RESP, ".visit_type", "default-changed", P)),
    R("clinic", "practitioners list now needs auth",
      [p1("      summary: Public list of practitioners\n      security: []\n", "      summary: Public list of practitioners\n")],
      [L("security-added", B, "GET /practitioners security")]),
    R("clinic", "booking: 201->200, 409 dropped, new required Idempotency-Key header",
      [p1("        '201':\n          description: Booked\n", "        '200':\n          description: Booked\n"),
       p1("        '409':\n          description: Slot no longer available\n", ""),
       p1("      operationId: bookAppointment\n      summary: Book an appointment\n",
          "      operationId: bookAppointment\n      summary: Book an appointment\n      parameters:\n        - name: Idempotency-Key\n"
          "          in: header\n          required: true\n          schema:\n            type: string\n")],
      [L("response-status-removed", B, f"{BOOK} response 201"), L("response-success-status-added", P, f"{BOOK} response 200"),
       L("response-error-status-removed", S, f"{BOOK} response 409"),
       L("request-parameter-added-required", B, f"{BOOK} parameter header.Idempotency-Key")],
      excl_prefixes=[f"{BOOK} response 201"]),
    R("clinic", "GET /appointments/{appointmentId} removed",
      [p1("    get:\n      operationId: getAppointment\n      parameters:\n        - name: appointmentId\n          in: path\n"
          "          required: true\n          schema:\n            type: string\n      responses:\n        '200':\n"
          "          description: The appointment\n          content:\n            application/json:\n              schema:\n"
          "                $ref: '#/components/schemas/Appointment'\n        '404':\n          $ref: '#/components/responses/NotFound'\n", "")],
      [L("operation-removed", B, "GET /appointments/{appointmentId}")], excl_ops=["GET /appointments/{appointmentId}"]),
    R("clinic", "path parameter appointmentId renamed to id",
      [p1("  /appointments/{appointmentId}:", "  /appointments/{id}:"), pall("        - name: appointmentId\n", "        - name: id\n")],
      [L("path-parameter-renamed", P, "GET /appointments/{id}"), L("path-parameter-renamed", P, "DELETE /appointments/{id}")],
      excl_ops=["GET /appointments/{appointmentId}", "DELETE /appointments/{appointmentId}"]),
    R("clinic", "cancel reason enum widened",
      [p1("enum: [patient_request, clinic_closed, practitioner_unavailable]", "enum: [patient_request, clinic_closed, practitioner_unavailable, duplicate_booking]")],
      [L("request-enum-value-added", S, "DELETE /appointments/{appointmentId} parameter query.reason")]),
    R("clinic", "insurance_number no longer nullable",
      [p1("        insurance_number:\n          type: string\n          nullable: true\n", "        insurance_number:\n          type: string\n")],
      at(PI_REQ, ".insurance_number", "request-became-non-nullable", B) + at(P_RESP, ".insurance_number", "response-became-non-nullable", S)),
    R("clinic", "created_at no longer required (allOf member)",
      [p1("          required: [id, created_at]", "          required: [id]")],
      at(P_RESP, ".created_at", "response-property-became-optional", B)),
    R("clinic", "name filter minLength raised",
      [p1("            minLength: 2", "            minLength: 3")],
      [L("request-constraint-tightened", B, "GET /patients parameter query.name")]),
    R("clinic", "new endpoint GET /practitioners/{practitionerId}",
      [p1("components:\n  securitySchemes:\n    clinicAuth:",
          "  /practitioners/{practitionerId}:\n    get:\n      operationId: getPractitioner\n      security: []\n      parameters:\n"
          "        - name: practitionerId\n          in: path\n          required: true\n          schema:\n            type: string\n"
          "      responses:\n        '200':\n          description: Practitioner\ncomponents:\n  securitySchemes:\n    clinicAuth:")],
      [L("operation-added", S, "GET /practitioners/{practitionerId}")]),
    R("clinic", "birth_date format date -> date-time",
      [p1("        birth_date:\n          type: string\n          format: date\n", "        birth_date:\n          type: string\n          format: date-time\n")],
      at(PI_REQ, ".birth_date", "request-format-changed", B) + at(P_RESP, ".birth_date", "response-format-changed", P)),
    R("clinic", "rename AppointmentBase -> AppointmentRequest", [pall("AppointmentBase", "AppointmentRequest")], [], kind="rename"),
    R("clinic", "docs: info description and summary",
      [p1("  description: Book and manage clinic appointments.", "  description: Book, reschedule and manage clinic appointments."),
       p1("      summary: Search patients\n", "      summary: Search patients by name\n")],
      [L("docs-changed", S, "info"), L("docs-changed", S, "GET /patients")], kind="docs"),
    R("clinic", "docs: response description",
      [p1("          description: Registered\n", "          description: Patient registered\n")],
      [L("docs-changed", S, "POST /patients response 201")], kind="docs"),
]

# ----------------------------------------------------------------------------- airline
SEG = [("POST /flights/search response 200", ".offers[].itinerary.segments[]"), ("POST /bookings response 201", ".segments[]"),
       ("GET /bookings/{pnr} response 200", ".segments[]")]
PASS_REQ = [("POST /bookings request body", ".passengers[]")]
PASS_RESP = [("POST /bookings response 201", ".passengers[]"), ("GET /bookings/{pnr} response 200", ".passengers[]")]
MONEY = [("POST /flights/search response 200", ".offers[].price"), ("POST /bookings response 201", ".total"),
         ("GET /bookings/{pnr} response 200", ".total"), ("DELETE /bookings/{pnr} response 200", ".refund")]
PAY_REQ = [("POST /bookings request body", ".payment")]
PAY_RESP = [("POST /bookings response 201", ".payment"), ("GET /bookings/{pnr} response 200", ".payment")]
AIR_OPS = ["POST /flights/search", "POST /bookings", "GET /bookings/{pnr}", "DELETE /bookings/{pnr}", "PUT /bookings/{pnr}/seats"]
SEATS = "PUT /bookings/{pnr}/seats"

RECIPES += [
    R("airline", "terminal no longer nullable (3.1 type list), deep",
      [p1("        terminal: {type: ['string', 'null']}", "        terminal: {type: string}")],
      at(SEG, ".departure.terminal", "response-became-non-nullable", S) + at(SEG, ".arrival.terminal", "response-became-non-nullable", S)),
    R("airline", "aircraft may now be null (3.1 type list)",
      [p1("        aircraft: {type: string}", "        aircraft: {type: ['string', 'null']}")],
      at(SEG, ".aircraft", "response-became-nullable", B)),
    R("airline", "AirportCode pattern changed (component used in request and deep in responses)",
      [p1("    AirportCode: {type: string, pattern: '^[A-Z]{3}$'}", "    AirportCode: {type: string, pattern: '^[A-Z]{3,4}$'}")],
      [L("request-constraint-tightened", B, "POST /flights/search request body .origin"),
       L("request-constraint-tightened", B, "POST /flights/search request body .destination")]
      + at(SEG, ".departure.airport", "response-constraint-tightened", S) + at(SEG, ".arrival.airport", "response-constraint-tightened", S)),
    R("airline", "flight_number maxLength raised",
      [p1("        flight_number: {type: string, maxLength: 7}", "        flight_number: {type: string, maxLength: 8}")],
      at(SEG, ".flight_number", "response-constraint-relaxed", P)),
    R("airline", "new VoucherPayment alternative in request and response oneOf",
      [pall("            - $ref: '#/components/schemas/WalletPayment'\n",
            "            - $ref: '#/components/schemas/WalletPayment'\n            - $ref: '#/components/schemas/VoucherPayment'\n"),
       p1("    BookingRequest:\n", "    VoucherPayment:\n      type: object\n      required: [kind, code]\n      properties:\n"
          "        kind: {type: string, enum: [voucher]}\n        code: {type: string}\n    BookingRequest:\n")],
      [L("request-variant-added", S, "POST /bookings request body .payment(oneOf:VoucherPayment)")]
      + at(PAY_RESP, "(oneOf:VoucherPayment)", "response-variant-added", P)),
    R("airline", "WalletPayment no longer accepted in requests",
      [p1("            - $ref: '#/components/schemas/WalletPayment'\n        contact_email:", "        contact_email:")],
      [L("request-variant-removed", B, "POST /bookings request body .payment(oneOf:WalletPayment)")],
      excl_prefixes=["POST /bookings request body .payment(oneOf:WalletPayment)"]),
    R("airline", "wallet enum widened inside a oneOf alternative",
      [p1("        wallet: {type: string, enum: [apple_pay, google_pay]}", "        wallet: {type: string, enum: [apple_pay, google_pay, samsung_pay]}")],
      [L("request-enum-value-added", S, "POST /bookings request body .payment(oneOf:WalletPayment).wallet")]
      + at(PAY_RESP, "(oneOf:WalletPayment).wallet", "response-enum-value-added", P)),
    R("airline", "passport number maxLength lowered (nested inline object)",
      [p1("            number: {type: string, maxLength: 20}", "            number: {type: string, maxLength: 12}")],
      at(PASS_REQ, ".passport.number", "request-constraint-tightened", B) + at(PASS_RESP, ".passport.number", "response-constraint-tightened", S)),
    R("airline", "Money.amount string -> number",
      [p1("        amount: {type: string}", "        amount: {type: number}")],
      at(MONEY, ".amount", "type-changed", B)),
    R("airline", "cabin default changed",
      [p1("default: economy}", "default: premium}")],
      [L("default-changed", P, "POST /flights/search request body .cabin")]),
    R("airline", "passengers maximum lowered",
      [p1("passengers: {type: integer, minimum: 1, maximum: 9}", "passengers: {type: integer, minimum: 1, maximum: 6}")],
      [L("request-constraint-tightened", B, "POST /flights/search request body .passengers")]),
    R("airline", "seats: body required, seat pattern, new field, 204->200",
      [p1("      requestBody:\n        content:\n          application/json:\n            schema:\n              type: array",
          "      requestBody:\n        required: true\n        content:\n          application/json:\n            schema:\n              type: array"),
       p1("                  seat: {type: string, pattern: '^[0-9]{1,2}[A-K]$'}\n",
          "                  seat: {type: string, pattern: '^[0-9]{1,2}[A-HJ-K]$'}\n                  extra_legroom: {type: boolean}\n"),
       p1("        '204': {description: Seats saved}", "        '200': {description: Seats saved}")],
      [L("request-body-became-required", B, f"{SEATS} request body"), L("request-constraint-tightened", B, f"{SEATS} request body [].seat"),
       L("request-property-added-optional", S, f"{SEATS} request body [].extra_legroom"),
       L("response-status-removed", B, f"{SEATS} response 204"), L("response-success-status-added", P, f"{SEATS} response 200")]),
    R("airline", "rename Endpoint -> FlightEndpoint",
      [pall("schemas/Endpoint'", "schemas/FlightEndpoint'"), p1("    Endpoint:\n", "    FlightEndpoint:\n")], [], kind="rename"),
    R("airline", "cancelled_at format date-time -> date",
      [p1("cancelled_at: {type: string, format: date-time}", "cancelled_at: {type: string, format: date}")],
      [L("response-format-changed", P, "DELETE /bookings/{pnr} response 200 .cancelled_at")]),
    R("airline", "booking status enum narrowed",
      [p1("status: {type: string, enum: [confirmed, ticketed, cancelled]}", "status: {type: string, enum: [confirmed, cancelled]}")],
      [L("response-enum-value-removed", S, "POST /bookings response 201 .status"), L("response-enum-value-removed", S, "GET /bookings/{pnr} response 200 .status")]),
    R("airline", "new required contact_phone",
      [p1("      required: [offer_id, passengers, payment]", "      required: [offer_id, passengers, payment, contact_phone]"),
       p1("        contact_email: {type: string, format: email}\n", "        contact_email: {type: string, format: email}\n        contact_phone: {type: string}\n")],
      [L("request-property-added-required", B, "POST /bookings request body .contact_phone")]),
    R("airline", "global auth switched from API key to OAuth2",
      [p1("security:\n  - agencyKey: []\n", "security:\n  - agencyOAuth: [bookings]\n"),
       p1("    agencyKey: {type: apiKey, in: header, name: X-Agency-Key}\n",
          "    agencyKey: {type: apiKey, in: header, name: X-Agency-Key}\n    agencyOAuth:\n      type: oauth2\n      flows:\n"
          "        clientCredentials:\n          tokenUrl: https://auth.skyroute.example/token\n          scopes: {bookings: Manage bookings}\n")],
      [L("security-changed", B, f"{op} security") for op in AIR_OPS]),
    R("airline", "402 response no longer documented",
      [p1("        '402':\n          description: Payment declined\n", "")],
      [L("response-error-status-removed", S, "POST /bookings response 402")]),
    R("airline", "second server added",
      [p1("  - url: https://booking.skyroute.example/api\n", "  - url: https://booking.skyroute.example/api\n  - url: https://booking-eu.skyroute.example/api\n")],
      [L("servers-changed", P, "servers")]),
    R("airline", "docs: field description",
      [p1("        offer_id: {type: string}\n        price:", "        offer_id: {type: string, description: 'Offer reference, valid for 20 minutes'}\n        price:")],
      [L("docs-changed", S, "POST /flights/search response 200 .offers[].offer_id")], kind="docs"),
    R("airline", "docs: summary added",
      [p1("      operationId: searchFlights\n", "      operationId: searchFlights\n      summary: Search flight offers\n")],
      [L("docs-changed", S, "POST /flights/search")], kind="docs"),
]

# ----------------------------------------------------------------------------- lms (YAML anchors)
SUB = "/courses/{courseId}/assignments/{assignmentId}/submissions"
COURSE_REQ = [("POST /courses request body", "")]
COURSE_RESP = [("GET /courses response 200", "[]"), ("POST /courses response 201", "")]
GRADE = [("GET /courses/{courseId}/enrolments response 200", "[].final_grade"),
         ("POST /courses/{courseId}/enrolments response 201", ".final_grade"),
         (f"GET {SUB} response 200", "[].grade"), (f"POST {SUB} response 201", ".grade")]
COURSE_ID_OPS = ["GET /courses/{courseId}/enrolments", "POST /courses/{courseId}/enrolments", f"GET {SUB}", f"POST {SUB}"]
READ_OPS = ["GET /courses", "GET /courses/{courseId}/enrolments", f"GET {SUB}"]
WRITE_OPS = ["POST /courses", "POST /courses/{courseId}/enrolments", f"POST {SUB}"]

RECIPES += [
    R("lms", "anchored grade schema: letter enum widened (4 aliases)",
      [p1("      letter: {type: string, enum: [A, B, C, D, F]}", "      letter: {type: string, enum: [A, B, C, D, F, P]}")],
      at(GRADE, ".letter", "response-enum-value-added", P)),
    R("lms", "anchored grade schema: max_score no longer required",
      [p1("    required: [score, max_score]", "    required: [score]")],
      at(GRADE, ".max_score", "response-property-became-optional", B)),
    R("lms", "anchored write scope requires an extra scope",
      [p1("    - campus_oauth: [lms.write]", "    - campus_oauth: [lms.write, lms.grade]")],
      [L("security-changed", B, f"{op} security") for op in WRITE_OPS]),
    R("lms", "anchored read scope needs no scope any more",
      [p1("    - campus_oauth: [lms.read]", "    - campus_oauth: []")],
      [L("security-relaxed", S, f"{op} security") for op in READ_OPS]),
    R("lms", "anchored courseId parameter: uuid format dropped",
      [p1("    schema: {type: string, format: uuid}\n  grade:", "    schema: {type: string}\n  grade:")],
      [L("request-format-removed", S, f"{op} parameter path.courseId") for op in COURSE_ID_OPS]),
    R("lms", "anchored page params: limit maximum lowered",
      [p1("schema: {type: integer, minimum: 1, maximum: 100, default: 25}", "schema: {type: integer, minimum: 1, maximum: 50, default: 25}")],
      [L("request-constraint-tightened", B, "GET /courses parameter query.limit")]),
    R("lms", "anchored page params: offset required",
      [p1("    - name: offset\n      in: query\n", "    - name: offset\n      in: query\n      required: true\n")],
      [L("request-parameter-became-required", B, "GET /courses parameter query.offset")]),
    R("lms", "course title maxLength lowered (schema shared by request and response)",
      [p1("        title: {type: string, maxLength: 120}", "        title: {type: string, maxLength: 80}")],
      at(COURSE_REQ, ".title", "request-constraint-tightened", B) + at(COURSE_RESP, ".title", "response-constraint-tightened", S)),
    R("lms", "readOnly id type changed (response only)",
      [p1("        id: {type: string, format: uuid, readOnly: true}", "        id: {type: integer, readOnly: true}")],
      at(COURSE_RESP, ".id", "type-changed", B)),
    R("lms", "new required readOnly created_at (response only)",
      [p1("      required: [id, code, title]", "      required: [id, code, title, created_at]"),
       p1("        term: {type: string, enum: [fall, spring, summer]}\n",
          "        term: {type: string, enum: [fall, spring, summer]}\n        created_at: {type: string, format: date-time, readOnly: true}\n")],
      at(COURSE_RESP, ".created_at", "response-property-added", S)),
    R("lms", "multipart comment maxLength lowered",
      [p1("                comment: {type: string, maxLength: 2000}", "                comment: {type: string, maxLength: 500}")],
      [L("request-constraint-tightened", B, f"POST {SUB} request body [multipart/form-data] .comment")]),
    R("lms", "submission body multipart -> JSON",
      [p1("          multipart/form-data:\n            schema:\n              type: object\n              required: [file]",
          "          application/json:\n            schema:\n              type: object\n              required: [file]")],
      [L("request-media-type-removed", B, f"POST {SUB} request body [multipart/form-data]"),
       L("request-media-type-added", S, f"POST {SUB} request body [application/json]")],
      excl_prefixes=[f"POST {SUB} request body"]),
    R("lms", "enrolment status filter enum narrowed",
      [p1("          schema: {type: string, enum: [active, withdrawn, completed]}", "          schema: {type: string, enum: [active, withdrawn]}")],
      [L("request-enum-value-removed", B, "GET /courses/{courseId}/enrolments parameter query.status")]),
    R("lms", "audit default changed",
      [p1("audit: {type: boolean, default: false}", "audit: {type: boolean, default: true}")],
      [L("default-changed", P, "POST /courses/{courseId}/enrolments request body .audit")]),
    R("lms", "path parameter assignmentId renamed",
      [p1("  /courses/{courseId}/assignments/{assignmentId}/submissions:", "  /courses/{courseId}/assignments/{assignmentNo}/submissions:"),
       pall("        - {name: assignmentId, in: path", "        - {name: assignmentNo, in: path")],
      [L("path-parameter-renamed", P, "GET /courses/{courseId}/assignments/{assignmentNo}/submissions"),
       L("path-parameter-renamed", P, "POST /courses/{courseId}/assignments/{assignmentNo}/submissions")],
      excl_ops=[f"GET {SUB}", f"POST {SUB}"]),
    R("lms", "docs: info and field description",
      [p1("  description: Courses, enrolments and assignments.", "  description: Courses, enrolments, assignments and grades."),
       p1("        term: {type: string, enum: [fall, spring, summer]}", "        term: {type: string, enum: [fall, spring, summer], description: Academic term}")],
      [L("docs-changed", S, "info")] + at(COURSE_REQ + COURSE_RESP, ".term", "docs-changed", S), kind="docs"),
]

# ----------------------------------------------------------------------------- iot
PATCH_REQ = "PATCH /devices/{deviceId} request body [application/merge-patch+json]"
DEV_RESP = [("GET /devices response 200", "[]"), ("PATCH /devices/{deviceId} response 200", "")]
READ_Q = "GET /devices/{deviceId}/readings"
INGEST = "POST /devices/{deviceId}/readings"

RECIPES += [
    R("iot", "map value maxLength lowered (additionalProperties)",
      [p1("      additionalProperties: {type: string, maxLength: 64}", "      additionalProperties: {type: string, maxLength: 32}")],
      [L("request-constraint-tightened", B, f"{PATCH_REQ} .labels.*")] + at(DEV_RESP, ".labels.*", "response-constraint-tightened", S)),
    R("iot", "map value type changed",
      [p1("      additionalProperties: {type: string, maxLength: 64}", "      additionalProperties: {type: integer}")],
      [L("type-changed", B, f"{PATCH_REQ} .labels.*")] + at(DEV_RESP, ".labels.*", "type-changed", B)),
    R("iot", "array-of-arrays inner item type changed",
      [p1("        maxItems: 2\n        items: {type: number}\n    Reading:", "        maxItems: 2\n        items: {type: string}\n    Reading:")],
      [L("type-changed", B, f"{PATCH_REQ} .geofence[][]")] + at(DEV_RESP, ".geofence[][]", "type-changed", B)),
    R("iot", "array-of-arrays inner maxItems raised",
      [p1("    Polygon:\n      type: array\n      items:\n        type: array\n        minItems: 2\n        maxItems: 2\n",
          "    Polygon:\n      type: array\n      items:\n        type: array\n        minItems: 2\n        maxItems: 3\n")],
      [L("request-constraint-relaxed", S, f"{PATCH_REQ} .geofence[]")] + at(DEV_RESP, ".geofence[]", "response-constraint-relaxed", P)),
    R("iot", "integer enum narrowed in merge-patch body",
      [p1("sampling_interval_s: {type: integer, enum: [10, 30, 60, 300]}", "sampling_interval_s: {type: integer, enum: [30, 60, 300]}")],
      [L("request-enum-value-removed", B, f"{PATCH_REQ} .sampling_interval_s")]),
    R("iot", "integer enum widened in request array items",
      [p1("quality: {type: integer, enum: [0, 1, 2]}", "quality: {type: integer, enum: [0, 1, 2, 3]}")],
      [L("request-enum-value-added", S, f"{INGEST} request body .readings[].quality")]),
    R("iot", "readings maxItems lowered",
      [p1("                  maxItems: 500", "                  maxItems: 100")],
      [L("request-constraint-tightened", B, f"{INGEST} request body .readings")]),
    R("iot", "API version header enum widened",
      [p1("schema: {type: string, enum: ['2025-01', '2026-01']}", "schema: {type: string, enum: ['2025-01', '2026-01', '2026-07']}")],
      [L("request-enum-value-added", S, "GET /devices parameter header.X-Api-Version")]),
    R("iot", "API version header becomes required",
      [p1("        - name: X-Api-Version\n          in: header\n", "        - name: X-Api-Version\n          in: header\n          required: true\n")],
      [L("request-parameter-became-required", B, "GET /devices parameter header.X-Api-Version")]),
    R("iot", "last_seen no longer nullable (3.1 type list)",
      [p1("last_seen: {type: ['string', 'null'], format: date-time}", "last_seen: {type: string, format: date-time}")],
      at(DEV_RESP, ".last_seen", "response-became-non-nullable", S)),
    R("iot", "device status enum widened",
      [p1("status: {type: string, enum: [online, offline, maintenance]}", "status: {type: string, enum: [online, offline, maintenance, decommissioned]}")],
      at(DEV_RESP, ".status", "response-enum-value-added", P)),
    R("iot", "query readings: metric optional, since format, series item type",
      [p1("{name: metric, in: query, required: true, schema", "{name: metric, in: query, schema"),
       p1("{name: since, in: query, schema: {type: string, format: date-time}}", "{name: since, in: query, schema: {type: string, format: date}}"),
       p1("                      items: {type: number}", "                      items: {type: string}")],
      [L("request-parameter-became-optional", S, f"{READ_Q} parameter query.metric"),
       L("request-format-changed", B, f"{READ_Q} parameter query.since"),
       L("type-changed", B, f"{READ_Q} response 200 .series[][]")]),
    R("iot", "X-Batch-Id response header removed",
      [p1("          headers:\n            X-Batch-Id: {schema: {type: string}}\n", "")],
      [L("response-header-removed", P, f"{INGEST} response 202 header X-Batch-Id")]),
    R("iot", "merge-patch media type replaced by JSON",
      [p1("          application/merge-patch+json:\n", "          application/json:\n")],
      [L("request-media-type-removed", B, PATCH_REQ), L("request-media-type-added", S, "PATCH /devices/{deviceId} request body [application/json]")],
      excl_prefixes=[PATCH_REQ]),
    R("iot", "coordinates minItems raised (response)",
      [p1("coordinates: {type: array, items: {type: number}, minItems: 2, maxItems: 2}", "coordinates: {type: array, items: {type: number}, minItems: 3, maxItems: 2}")],
      at(DEV_RESP, ".location.coordinates", "response-constraint-tightened", S)),
    R("iot", "security scheme bearer -> basic",
      [p1("    deviceToken: {type: http, scheme: bearer, bearerFormat: opaque}", "    deviceToken: {type: http, scheme: basic}")],
      [L("security-scheme-changed", B, "securityScheme deviceToken")]),
    R("iot", "rename Polygon -> GeoFence", [pall("schemas/Polygon'", "schemas/GeoFence'"), p1("    Polygon:\n", "    GeoFence:\n")], [], kind="rename"),
    R("iot", "new endpoint DELETE /devices/{deviceId}",
      [p1("  /devices/{deviceId}/readings:\n", "    delete:\n      operationId: retireDevice\n      parameters:\n"
          "        - {name: deviceId, in: path, required: true, schema: {type: string}}\n      responses:\n"
          "        '204': {description: Retired}\n  /devices/{deviceId}/readings:\n")],
      [L("operation-added", S, "DELETE /devices/{deviceId}")]),
    R("iot", "firmware pattern removed (response)",
      [p1("        firmware: {type: string, pattern: '^[0-9]+\\.[0-9]+\\.[0-9]+$'}", "        firmware: {type: string}")],
      at(DEV_RESP, ".firmware", "response-constraint-relaxed", P)),
    R("iot", "docs: field description",
      [p1("        value: {type: number}", "        value: {type: number, description: Measured value in SI units}")],
      [L("docs-changed", S, f"{INGEST} request body .readings[].value")], kind="docs"),
]

# ----------------------------------------------------------------------------- real estate
LI_REQ = [("POST /listings request body", ""), ("PUT /listings/{listingId} request body", "")]
L_RESP = [("GET /listings response 200", ".results[]"), ("GET /listings response 200 [application/xml]", ".results[]"),
          ("POST /listings response 201", ""), ("GET /listings/{listingId} response 200", ""), ("PUT /listings/{listingId} response 200", "")]
RE_OPS = ["GET /listings", "POST /listings", "GET /listings/{listingId}", "PUT /listings/{listingId}", "POST /listings/{listingId}/viewings"]
VIEW = "POST /listings/{listingId}/viewings"
RL = ["GET /listings response 200 header X-RateLimit-Remaining", "GET /listings/{listingId} response 200 header X-RateLimit-Remaining"]

RECIPES += [
    R("realestate", "API-key alternative removed from global security",
      [p1("security:\n  - partnerKey: []\n  - partnerOAuth: [listings]\n", "security:\n  - partnerOAuth: [listings]\n")],
      [L("security-changed", B, f"{op} security") for op in RE_OPS]),
    R("realestate", "third global security alternative added",
      [p1("security:\n  - partnerKey: []\n  - partnerOAuth: [listings]\n", "security:\n  - partnerKey: []\n  - partnerOAuth: [listings]\n  - partnerJwt: []\n"),
       p1("    partnerKey: {type: apiKey, in: header, name: X-Partner-Key}\n",
          "    partnerKey: {type: apiKey, in: header, name: X-Partner-Key}\n    partnerJwt: {type: http, scheme: bearer, bearerFormat: JWT}\n")],
      [L("security-relaxed", S, f"{op} security") for op in RE_OPS]),
    R("realestate", "agent profile now needs auth",
      [p1("      operationId: getAgent\n      security: []\n", "      operationId: getAgent\n")],
      [L("security-added", B, "GET /agents/{agentId} security")]),
    R("realestate", "shared requestBodies component becomes optional",
      [p1("    ListingBody:\n      required: true\n", "    ListingBody:\n      required: false\n")],
      [L("request-body-became-optional", S, "POST /listings request body"), L("request-body-became-optional", S, "PUT /listings/{listingId} request body")]),
    R("realestate", "new required permit_number (allOf base)",
      [p1("      required: [title, price, address, type]", "      required: [title, price, address, type, permit_number]"),
       p1("        amenities: {type: array, items: {type: string}, uniqueItems: true}\n",
          "        amenities: {type: array, items: {type: string}, uniqueItems: true}\n        permit_number: {type: string, pattern: '^[0-9]{10}$'}\n")],
      at(LI_REQ, ".permit_number", "request-property-added-required", B) + at(L_RESP, ".permit_number", "response-property-added", S)),
    R("realestate", "city enum widened (nested component, json + xml)",
      [p1("enum: [Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah]", "enum: [Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah, Fujairah]")],
      at(LI_REQ, ".address.city", "request-enum-value-added", S) + at(L_RESP, ".address.city", "response-enum-value-added", P)),
    R("realestate", "geo.lat number -> string (4 levels deep)",
      [p1("            lat: {type: number}", "            lat: {type: string}")],
      at(LI_REQ + L_RESP, ".address.geo.lat", "type-changed", B)),
    R("realestate", "XML response removed",
      [p1("            application/xml:\n              schema:\n                type: object\n                properties:\n"
          "                  results: {type: array, items: {$ref: '#/components/schemas/Listing'}}\n                  total: {type: integer}\n", "")],
      [L("response-media-type-removed", B, "GET /listings response 200 [application/xml]")],
      excl_prefixes=["GET /listings response 200 [application/xml]"]),
    R("realestate", "shared header component type changed",
      [p1("      description: Calls left in this window\n      schema: {type: integer}", "      description: Calls left in this window\n      schema: {type: string}")],
      [L("type-changed", B, loc) for loc in RL]),
    R("realestate", "rate-limit header removed from one operation",
      [p1("          description: Listing\n          headers:\n            X-RateLimit-Remaining: {$ref: '#/components/headers/RateLimit'}\n",
          "          description: Listing\n")],
      [L("response-header-removed", P, RL[1])], excl_prefixes=[RL[1]]),
    R("realestate", "listing status enum narrowed (allOf member)",
      [p1("enum: [active, under_offer, sold, withdrawn]", "enum: [active, under_offer, sold]")],
      at(L_RESP, ".status", "response-enum-value-removed", S)),
    R("realestate", "published_at no longer nullable",
      [p1("published_at: {type: string, format: date-time, nullable: true}", "published_at: {type: string, format: date-time}")],
      at(L_RESP, ".published_at", "response-became-non-nullable", S)),
    R("realestate", "search: enum narrowed, new required param, param removed, minimum raised",
      [p1("{name: bedrooms, in: query, schema: {type: integer, enum: [0, 1, 2, 3, 4, 5]}}", "{name: bedrooms, in: query, schema: {type: integer, enum: [1, 2, 3, 4, 5]}}"),
       p1("        - {name: city, in: query, required: true, schema: {type: string}}\n",
          "        - {name: city, in: query, required: true, schema: {type: string}}\n        - {name: country, in: query, required: true, schema: {type: string, enum: [AE]}}\n"),
       p1("        - {name: furnished, in: query, schema: {type: boolean}}\n", ""),
       p1("{name: min_price, in: query, schema: {type: integer, minimum: 0}}", "{name: min_price, in: query, schema: {type: integer, minimum: 1000}}")],
      [L("request-enum-value-removed", B, "GET /listings parameter query.bedrooms"),
       L("request-parameter-added-required", B, "GET /listings parameter query.country"),
       L("request-parameter-removed", P, "GET /listings parameter query.furnished"),
       L("request-constraint-tightened", B, "GET /listings parameter query.min_price")]),
    R("realestate", "viewings path renamed",
      [p1("  /listings/{listingId}/viewings:", "  /listings/{listingId}/viewing-requests:")],
      [L("operation-removed", B, VIEW), L("operation-added", S, "POST /listings/{listingId}/viewing-requests")], excl_ops=[VIEW]),
    R("realestate", "viewing message relaxed, slot format changed",
      [p1("message: {type: string, maxLength: 500}", "message: {type: string, maxLength: 1000}"),
       p1("slot: {type: string, format: date-time}", "slot: {type: string, format: date}")],
      [L("request-constraint-relaxed", S, f"{VIEW} request body .message"), L("request-format-changed", B, f"{VIEW} request body .slot")]),
    R("realestate", "amenities uniqueItems removed",
      [p1("amenities: {type: array, items: {type: string}, uniqueItems: true}", "amenities: {type: array, items: {type: string}}")],
      at(LI_REQ, ".amenities", "request-constraint-relaxed", S) + at(L_RESP, ".amenities", "response-constraint-relaxed", P)),
    R("realestate", "rename ListingInput -> ListingFields", [pall("ListingInput", "ListingFields")], [], kind="rename"),
    R("realestate", "operationId changed",
      [p1("      operationId: searchListings", "      operationId: findListings")],
      [L("operation-id-changed", P, "GET /listings")]),
    R("realestate", "PUT listing deprecated",
      [p1("      operationId: updateListing\n", "      operationId: updateListing\n      deprecated: true\n")],
      [L("operation-deprecated", S, "PUT /listings/{listingId}")]),
    R("realestate", "docs: shared header description",
      [p1("      description: Calls left in this window\n", "      description: Calls left in the current one-minute window\n")],
      [L("docs-changed", S, loc) for loc in RL], kind="docs"),
    R("realestate", "docs: API title",
      [p1("  title: HomeFinder Listings API", "  title: HomeFinder Property Listings API")],
      [L("docs-changed", S, "info")], kind="docs"),
]

# ----------------------------------------------------------------------------- claims
CB_REQ = [("POST /claims request body", "")]
CB_RESP = [("POST /claims response 201", ""), ("GET /claims/{claimId} response 200", "")]
POLICY = "GET /policies/{policyNo} response 200"
DOCS = "POST /claims/{claimId}/documents"
VI = ".incident(oneOf:VehicleIncident)"

RECIPES += [
    R("claims", "new TravelIncident alternative",
      [p1("            - $ref: '#/components/schemas/PropertyIncident'\n",
          "            - $ref: '#/components/schemas/PropertyIncident'\n            - $ref: '#/components/schemas/TravelIncident'\n"),
       p1("    ThirdParty:\n", "    TravelIncident:\n      type: object\n      title: TravelIncident\n      required: [kind, trip_id]\n      properties:\n"
          "        kind: {type: string, enum: [travel]}\n        trip_id: {type: string}\n    ThirdParty:\n")],
      at(CB_REQ, ".incident(oneOf:TravelIncident)", "request-variant-added", S) + at(CB_RESP, ".incident(oneOf:TravelIncident)", "response-variant-added", P)),
    R("claims", "PropertyIncident alternative removed",
      [p1("            - $ref: '#/components/schemas/PropertyIncident'\n", "")],
      at(CB_REQ, ".incident(oneOf:PropertyIncident)", "request-variant-removed", B) + at(CB_RESP, ".incident(oneOf:PropertyIncident)", "response-variant-removed", S),
      excl_prefixes=[f"{b} .incident(oneOf:PropertyIncident)" for b, _ in CB_REQ + CB_RESP]),
    R("claims", "damage enum widened inside oneOf alternative",
      [p1("damage: {type: string, enum: [minor, major, total_loss]}", "damage: {type: string, enum: [minor, moderate, major, total_loss]}")],
      at(CB_REQ, f"{VI}.damage", "request-enum-value-added", S) + at(CB_RESP, f"{VI}.damage", "response-enum-value-added", P)),
    R("claims", "plate maxLength lowered inside oneOf alternative",
      [p1("        plate: {type: string, maxLength: 10}", "        plate: {type: string, maxLength: 8}")],
      at(CB_REQ, f"{VI}.plate", "request-constraint-tightened", B) + at(CB_RESP, f"{VI}.plate", "response-constraint-tightened", S)),
    R("claims", "third_party anyOf-with-null -> plain $ref (not nullable)",
      [p1("        third_party:\n          anyOf:\n            - $ref: '#/components/schemas/ThirdParty'\n            - type: 'null'\n",
          "        third_party: {$ref: '#/components/schemas/ThirdParty'}\n")],
      at(CB_REQ, f"{VI}.third_party", "request-became-non-nullable", B) + at(CB_RESP, f"{VI}.third_party", "response-became-non-nullable", S)),
    R("claims", "ThirdParty.insurer becomes required (behind anyOf-null)",
      [p1("    ThirdParty:\n      type: object\n      properties:", "    ThirdParty:\n      type: object\n      required: [insurer]\n      properties:")],
      at(CB_REQ, f"{VI}.third_party.insurer", "request-property-became-required", B)
      + at(CB_RESP, f"{VI}.third_party.insurer", "response-property-became-required", S)),
    R("claims", "currency enum narrowed (Amount used in 8 places)",
      [p1("currency: {type: string, enum: [AED, OMR, QAR]}", "currency: {type: string, enum: [AED, OMR]}")],
      at(CB_REQ, ".estimated_loss.currency", "request-enum-value-removed", B)
      + at(CB_RESP, ".estimated_loss.currency", "response-enum-value-removed", S) + at(CB_RESP, ".payout.currency", "response-enum-value-removed", S)
      + [L("response-enum-value-removed", S, f"{POLICY} .cover.limits.{k}.currency") for k in ("per_claim", "annual", "excess")]),
    R("claims", "occurred_at format date-time -> date",
      [p1("occurred_at: {type: string, format: date-time}", "occurred_at: {type: string, format: date}")],
      at(CB_REQ, ".occurred_at", "request-format-changed", B) + at(CB_RESP, ".occurred_at", "response-format-changed", P)),
    R("claims", "contact_phone required (allOf member)",
      [p1("        - type: object\n          properties:\n            contact_phone: {type: string}",
          "        - type: object\n          required: [contact_phone]\n          properties:\n            contact_phone: {type: string}")],
      [L("request-property-became-required", B, "POST /claims request body .contact_phone")]),
    R("claims", "claim status enum widened",
      [p1("enum: [submitted, assessing, approved, rejected, paid]", "enum: [submitted, assessing, approved, rejected, paid, withdrawn]")],
      at(CB_RESP, ".status", "response-enum-value-added", P)),
    R("claims", "getClaim needs an extra scope",
      [p1("      operationId: getClaim\n      security:\n        - claimsAuth: ['claims:read']\n",
          "      operationId: getClaim\n      security:\n        - claimsAuth: ['claims:read', 'claims:admin']\n"),
       p1("            'claims:write': File claims\n", "            'claims:write': File claims\n            'claims:admin': Administer claims\n")],
      [L("security-changed", B, "GET /claims/{claimId} security")]),
    R("claims", "documents: enum narrowed, new media type, response max lowered, docs",
      [p1("enum: [photo, police_report, invoice, medical_report]", "enum: [photo, police_report, invoice]"),
       p1("          application/octet-stream:\n            schema: {type: string, format: binary}\n",
          "          application/octet-stream:\n            schema: {type: string, format: binary}\n          image/jpeg:\n            schema: {type: string, format: binary}\n"),
       p1("size_bytes: {type: integer, maximum: 10485760}", "size_bytes: {type: integer, maximum: 5242880}"),
       p1("          description: Stored\n", "          description: Document stored\n")],
      [L("request-enum-value-removed", B, f"{DOCS} parameter query.kind"), L("request-media-type-added", S, f"{DOCS} request body [image/jpeg]"),
       L("response-constraint-tightened", S, f"{DOCS} response 201 .size_bytes"), L("docs-changed", S, f"{DOCS} response 201")]),
    R("claims", "policy limits.excess removed (deep)",
      [p1("                          excess: {$ref: '#/components/schemas/Amount'}\n", "")],
      [L("response-property-removed", B, f"{POLICY} .cover.limits.excess")], excl_prefixes=[f"{POLICY} .cover.limits.excess"]),
    R("claims", "holder id_last4 pattern removed",
      [p1("id_last4: {type: string, pattern: '^[0-9]{4}$'}", "id_last4: {type: string}")],
      [L("response-constraint-relaxed", P, f"{POLICY} .holder.id_last4")]),
    R("claims", "path parameter policyNo renamed",
      [p1("  /policies/{policyNo}:", "  /policies/{policyNumber}:"), p1("        - {name: policyNo, in: path", "        - {name: policyNumber, in: path")],
      [L("path-parameter-renamed", P, "GET /policies/{policyNumber}")], excl_ops=["GET /policies/{policyNo}"]),
    R("claims", "rename VehicleIncident -> MotorIncident (oneOf alternative)",
      [pall("schemas/VehicleIncident'", "schemas/MotorIncident'"), p1("    VehicleIncident:\n", "    MotorIncident:\n")], [],
      kind="rename", singles_only=True),
    R("claims", "422 response no longer documented",
      [p1("        '422': {description: Invalid claim}\n", "")],
      [L("response-error-status-removed", S, "POST /claims response 422")]),
    R("claims", "global scope requirement extended",
      [p1("security:\n  - claimsAuth: ['claims:write']\n", "security:\n  - claimsAuth: ['claims:write', 'claims:submit']\n"),
       p1("            'claims:read': Read claims\n", "            'claims:submit': Submit claims\n            'claims:read': Read claims\n")],
      [L("security-changed", B, "POST /claims security"), L("security-changed", B, f"{DOCS} security")]),
    R("claims", "description maxLength lowered",
      [p1("description: {type: string, maxLength: 4000}", "description: {type: string, maxLength: 2000}")],
      at(CB_REQ, ".description", "request-constraint-tightened", B) + at(CB_RESP, ".description", "response-constraint-tightened", S)),
    R("claims", "docs: request example added",
      [p1("            schema: {$ref: '#/components/schemas/ClaimSubmission'}\n",
          "            schema: {$ref: '#/components/schemas/ClaimSubmission'}\n"
          "            example: {policy_no: SC-000000001, occurred_at: '2026-01-05T10:00:00Z', incident: {kind: property, cause: flood}}\n")],
      [L("docs-changed", S, "POST /claims request body")], kind="docs"),
]


# ----------------------------------------------------------------------------- building pairs
def apply(text, recipes):
    """Apply recipes' patches (renames last). Returns None if a patch does not apply cleanly."""
    for rec in sorted(recipes, key=lambda r: r["kind"] == "rename"):
        for old, new, count in rec["patches"]:
            n = text.count(old)
            if (count == 1 and n != 1) or n == 0:
                return None
            text = text.replace(old, new)
    return text


def _op_of(loc):
    parts = loc.split(" ")
    return f"{parts[0]} {parts[1]}" if len(parts) > 1 and parts[0].isupper() and parts[1].startswith("/") else None


def compatible(recipes):
    for a in recipes:
        for b in recipes:
            if a is b:
                continue
            if a.get("singles_only") or b.get("singles_only"):
                return False
            for lab in b["labels"]:
                if _op_of(lab["location"]) in a["excl_ops"]:
                    return False
                if any(lab["location"].startswith(p) for p in a["excl_prefixes"]):
                    return False
            if {l["location"] for l in a["labels"]} & {l["location"] for l in b["labels"]}:
                return False
    return True


_VER = re.compile(r"^(?P<v>[vV]?)(?P<a>\d+)\.(?P<b>\d+)\.(?P<c>\d+)$")


def new_version(old, scenario):
    m = _VER.match(old)
    v, a, b, c = m["v"], int(m["a"]), int(m["b"]), int(m["c"])
    zero = a == 0
    return {
        "same": old,
        "patch": f"{v}{a}.{b}.{c + 1}",
        "minor": f"{v}{a}.{b + 1}.0",
        "major": f"{v}0.{b + 1}.0" if zero else f"{v}{a + 1}.0.0",
        "major-prerelease": f"{v}0.{b + 1}.0-rc.1" if zero else f"{v}{a + 1}.0.0-beta.1",
        "two-part-minor": f"{a}.{b + 1}",
        "two-part-major": f"0.{b + 1}" if zero else f"{a + 1}.0",
        "nonsemver": "build-2026-12",
    }[scenario]


def expected_major(old, new):
    """The documented rule, re-implemented here independently of specguard/version.py."""
    def parse(s):
        m = re.match(r"^[vV]?(\d+)(?:\.(\d+)(?:\.(\d+)(?:-[0-9A-Za-z.-]+)?)?)?$", s)
        return None if not m else tuple(int(x or 0) for x in m.groups())
    o, n = parse(old), parse(new)
    if o is None or n is None:
        return False
    if o[0] == 0:
        return n[0] > 0 or n[1] > o[1]
    return n[0] > o[0]


SCENARIOS = ["same", "same", "same", "patch", "minor", "major", "major", "major-prerelease", "two-part-minor", "two-part-major", "nonsemver"]


def set_version(text, version):
    return re.sub(r"(?m)^  version: .*$", f"  version: '{version}'", text, count=1)


def to_output(text, fmt, style):
    if fmt == "yaml":
        return text
    doc = yaml.safe_load(text)
    return json.dumps(doc, indent=2 if style == 0 else None, separators=None if style == 0 else (",", ":")) + "\n"


def make_row(pid, api, recipes, kind, rng, scenario=None, fmt=None, new_text=None):
    base = APIS[api]
    old_v = re.search(r"(?m)^  version: (.*)$", base)[1].strip()
    scenario = scenario or rng.choice(SCENARIOS)
    nv = new_version(old_v, scenario)
    new = new_text if new_text is not None else apply(base, recipes)
    if new is None:
        return None
    new = set_version(new, nv)
    if fmt is None:
        fmt = "yaml" if api == "lms" or rng.random() < 0.65 else "json"
    style = rng.choice([0, 1])
    labels, seen = [], set()
    for rec in recipes:
        for lab in rec["labels"]:
            key = (lab["rule"], lab["location"])
            if key not in seen:
                seen.add(key)
                labels.append(lab)
    breaking = any(l["severity"] == B for l in labels)
    return {"id": pid, "api": api, "kind": kind, "mutations": [r["name"] for r in recipes], "version_scenario": scenario,
            "old_version": old_v, "new_version": nv, "format": fmt,
            "old": to_output(base, fmt, 0), "new": to_output(new, fmt, style),
            "expected": sorted(labels, key=lambda l: (l["location"], l["rule"])),
            "expected_fail": breaking and not expected_major(old_v, nv)}


def build_holdout():
    rng = random.Random(SEED)
    rows = []

    def add(row):
        if row is not None:
            row["id"] = f"holdout-{len(rows) + 1:03d}"
            rows.append(row)
            return True
        return False

    changes = [r for r in RECIPES if r["kind"] == "change"]
    renames = [r for r in RECIPES if r["kind"] == "rename"]
    docs = [r for r in RECIPES if r["kind"] == "docs"]
    by_api = {}
    for r in changes:
        by_api.setdefault(r["api"], []).append(r)

    # 1) 60 single-recipe pairs
    for rec in rng.sample(changes, 60):
        add(make_row("", rec["api"], [rec], "single", rng))
    # 2) 40 combinations of 2-4 recipes on one API, sometimes with a renamed component
    made = 0
    while made < 40:
        api = rng.choice(sorted(by_api))
        k = rng.choice([2, 3, 3, 4])
        combo = rng.sample(by_api[api], min(k, len(by_api[api])))
        extra = [r for r in renames if r["api"] == api and not r["singles_only"]]
        if extra and rng.random() < 0.35:
            combo = combo + extra
        if not compatible(combo):
            continue
        if add(make_row("", api, combo, "multi", rng)):
            made += 1
    # 3) 10 no-op pairs: renamed components, anchors expanded, reformatted
    for rec in renames:
        add(make_row("", rec["api"], [rec], "no-op", rng, scenario=rng.choice(["same", "patch"])))
    expanded = dump(yaml.safe_load(APIS["lms"]))      # anchors and aliases written out in full
    add(make_row("", "lms", [], "no-op", rng, scenario="same", fmt="yaml", new_text=expanded))
    for api in ("clinic", "airline", "iot", "claims"):
        add(make_row("", api, [], "no-op", rng, scenario="patch", fmt="json"))
    # 4) 10 docs-only pairs
    for i in range(10):
        if i < len(docs):
            combo = [docs[i]]
        else:
            api = rng.choice(sorted({d["api"] for d in docs}))
            same = [d for d in docs if d["api"] == api]
            combo = same if compatible(same) else same[:1]
        add(make_row("", combo[0]["api"], combo, "docs-only", rng, scenario=rng.choice(["same", "patch", "minor"])))
    return rows


def main():
    rows = build_holdout()
    from make_dev import write_jsonl_gz
    write_jsonl_gz(rows, ROOT / "data" / "holdout.jsonl.gz")
    print(f"wrote data/holdout.jsonl.gz: {len(rows)} pairs, {sum(len(r['expected']) for r in rows)} labelled changes")


if __name__ == "__main__":
    main()
