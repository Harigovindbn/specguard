"""Build the labelled DEV set (data/dev.jsonl.gz): realistic base specs + labelled mutations.

Seeded and deterministic. Every mutation knows the changes it causes: the rule, the
severity and the exact location, following the semantics documented in the README rule
table. Changes to a shared component are labelled at every place that component is used
(request side and response side get their own severity).

    python scripts/make_dev.py
"""

import copy
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yaml_emit import dump  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261206
B, P, S = "breaking", "possibly-breaking", "safe"
METHODS = ("GET", "PUT", "POST", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE")


# ----------------------------------------------------------------------------- schema helpers
def ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def string(desc, **kw):
    return {"type": "string", "description": desc, **kw}


def integer(desc, **kw):
    return {"type": "integer", "description": desc, **kw}


def number(desc, **kw):
    return {"type": "number", "description": desc, **kw}


def boolean(desc, **kw):
    return {"type": "boolean", "description": desc, **kw}


def array(desc, items, **kw):
    return {"type": "array", "description": desc, "items": items, **kw}


def F(name, schema, req=False, create=None, update=False, ro=False):
    """A resource field. create: None / 'opt' / 'req'."""
    return {"name": name, "schema": schema, "req": req, "create": create, "update": update, "ro": ro}


def obj(fields, required):
    return {"type": "object", "required": list(required), "properties": dict(fields)} if required else \
        {"type": "object", "properties": dict(fields)}


# ----------------------------------------------------------------------------- base APIs
def money(amount_as_string=False):
    amount = string("Decimal amount as a string, two decimals.", pattern="^-?[0-9]+\\.[0-9]{2}$") if amount_as_string \
        else number("Amount in major units.", format="double", minimum=0)
    return obj([("amount", amount),
                ("currency", string("ISO 4217 currency code.", enum=["AED", "USD", "EUR", "INR"], default="AED"))],
               ["amount", "currency"])


API_SHOP = {
    "key": "shop", "title": "Acme Shop Orders API", "version": "1.4.0",
    "server": "https://api.acme-shop.example/v1", "auth": "bearer",
    "components": {
        "Money": money(),
        "Address": obj([("line1", string("Street and building.", maxLength=120)),
                        ("line2", string("Apartment, floor.", nullable=True)),
                        ("city", string("City name.")),
                        ("country", string("ISO country code.", pattern="^[A-Z]{2}$")),
                        ("postcode", string("Postal code.", maxLength=10))],
                       ["line1", "city", "country"]),
        "OrderLine": obj([("sku", string("Product SKU.", maxLength=32)),
                          ("quantity", integer("Units ordered.", minimum=1, maximum=999)),
                          ("unit_price", ref("Money")),
                          ("discount_code", string("Optional discount code.", maxLength=20))],
                         ["sku", "quantity", "unit_price"]),
    },
    "resources": [
        {"name": "Order", "plural": "orders", "param": "orderId", "param_schema": {"type": "string", "format": "uuid"},
         "ops": ["list", "create", "get", "update", "delete"],
         "list_params": [("status", {"type": "string", "enum": ["pending", "paid", "shipped", "delivered", "cancelled"]}),
                         ("created_after", {"type": "string", "format": "date"})],
         "actions": [("post", "cancel", "Cancel an order", "Order")],
         "fields": [
             F("id", string("Order id.", format="uuid", readOnly=True), req=True, ro=True),
             F("status", string("Order status.", enum=["pending", "paid", "shipped", "delivered", "cancelled"]), req=True),
             F("customer_id", string("Customer who placed the order.", maxLength=36), req=True, create="req"),
             F("lines", array("Order lines.", ref("OrderLine"), minItems=1), req=True, create="req"),
             F("shipping_address", ref("Address"), create="opt", update=True),
             F("total", ref("Money"), req=True),
             F("notes", string("Free-text delivery notes.", maxLength=500, nullable=True), create="opt", update=True),
             F("delivery_date", string("Requested delivery date.", format="date"), create="opt", update=True),
             F("gift_wrap", boolean("Wrap as a gift.", default=False), create="opt", update=True),
             F("created_at", string("Creation time.", format="date-time"), req=True),
         ]},
        {"name": "Product", "plural": "products", "param": "sku", "param_schema": {"type": "string", "maxLength": 32},
         "ops": ["list", "create", "get"], "public": ["list", "get"],
         "list_params": [("category", {"type": "string", "enum": ["electronics", "fashion", "home", "grocery"]})],
         "fields": [
             F("sku", string("Stock keeping unit.", maxLength=32), req=True, create="req"),
             F("name", string("Display name.", maxLength=200), req=True, create="req", update=True),
             F("description", string("Long description.", nullable=True), create="opt", update=True),
             F("price", ref("Money"), req=True, create="req", update=True),
             F("stock", integer("Units in stock.", minimum=0), req=True, create="opt"),
             F("category", string("Category.", enum=["electronics", "fashion", "home", "grocery"]), req=True, create="req"),
             F("tags", array("Search tags.", {"type": "string"}, maxItems=10), create="opt"),
         ]},
    ],
}

API_BANK = {
    "key": "bank", "title": "Gulf Retail Banking API", "version": "2.3.1",
    "server": "https://openbanking.gulfbank.example/api/v2", "auth": "oauth2",
    "components": {
        "Money": money(amount_as_string=True),
        "Counterparty": obj([("name", string("Account holder name.", maxLength=70)),
                             ("iban", string("IBAN.", pattern="^AE[0-9]{21}$")),
                             ("bank_name", string("Bank name.", nullable=True))],
                            ["name", "iban"]),
    },
    "resources": [
        {"name": "Account", "plural": "accounts", "param": "accountId", "param_schema": {"type": "string", "maxLength": 24},
         "ops": ["list", "create", "get", "update"], "scope": "accounts",
         "list_params": [("type", {"type": "string", "enum": ["current", "savings", "deposit"]})],
         "fields": [
             F("id", string("Account id.", readOnly=True), req=True, ro=True),
             F("iban", string("IBAN.", pattern="^AE[0-9]{21}$"), req=True),
             F("type", string("Account type.", enum=["current", "savings", "deposit"]), req=True, create="req"),
             F("currency", string("Account currency.", enum=["AED", "USD", "EUR"]), req=True, create="req"),
             F("balance", ref("Money"), req=True),
             F("status", string("Account status.", enum=["active", "frozen", "closed"]), req=True),
             F("opened_on", string("Opening date.", format="date"), req=True),
             F("nickname", string("Customer nickname for the account.", maxLength=40, nullable=True), create="opt", update=True),
             F("overdraft_limit", number("Approved overdraft.", minimum=0, maximum=50000), create="opt", update=True),
         ]},
        {"name": "Transfer", "plural": "transfers", "param": "transferId", "param_schema": {"type": "string", "format": "uuid"},
         "ops": ["list", "create", "get"], "scope": "transfers",
         "list_params": [("status", {"type": "string", "enum": ["initiated", "processing", "completed", "failed", "reversed"]}),
                         ("from_date", {"type": "string", "format": "date"})],
         "create_header": "Idempotency-Key",
         "actions": [("post", "cancel", "Cancel a scheduled transfer", "Transfer")],
         "fields": [
             F("id", string("Transfer id.", format="uuid", readOnly=True), req=True, ro=True),
             F("from_account", string("Debit account id.", maxLength=24), req=True, create="req"),
             F("to", ref("Counterparty"), req=True, create="req"),
             F("amount", ref("Money"), req=True, create="req"),
             F("reference", string("Payment reference.", maxLength=35), create="opt"),
             F("purpose_code", string("Purpose of payment code.", enum=["SAL", "RNT", "EDU", "FAM", "GDS"]), req=True, create="req"),
             F("status", string("Transfer status.", enum=["initiated", "processing", "completed", "failed", "reversed"]), req=True),
             F("scheduled_for", string("Future execution date.", format="date", nullable=True), create="opt"),
             F("created_at", string("Creation time.", format="date-time"), req=True),
         ]},
        {"name": "Beneficiary", "plural": "beneficiaries", "param": "beneficiaryId", "param_schema": {"type": "string"},
         "ops": ["list", "create", "delete"], "scope": "accounts",
         "fields": [
             F("id", string("Beneficiary id.", readOnly=True), req=True, ro=True),
             F("counterparty", ref("Counterparty"), req=True, create="req"),
             F("nickname", string("Short label.", maxLength=30), create="opt"),
             F("daily_limit", number("Daily transfer limit.", minimum=0), create="opt"),
         ]},
    ],
}

API_HR = {
    "key": "hr", "title": "PeopleDesk HR API", "version": "0.9.2",
    "server": "https://hr.peopledesk.example/api", "auth": "bearer",
    "components": {
        "Contact": obj([("name", string("Contact name.", maxLength=80)),
                        ("phone", string("Phone number in E.164 format.", pattern="^\\+[1-9][0-9]{7,14}$")),
                        ("relation", string("Relationship.", enum=["spouse", "parent", "sibling", "friend", "other"]))],
                       ["name", "phone"]),
    },
    "resources": [
        {"name": "Employee", "plural": "employees", "param": "employeeId", "param_schema": {"type": "integer", "minimum": 1},
         "ops": ["list", "create", "get", "update", "delete"],
         "list_params": [("department_id", {"type": "integer"}),
                         ("employment_type", {"type": "string", "enum": ["full_time", "part_time", "contractor", "intern"]})],
         "fields": [
             F("id", integer("Employee number.", readOnly=True), req=True, ro=True),
             F("first_name", string("Given name.", maxLength=50), req=True, create="req", update=True),
             F("last_name", string("Family name.", maxLength=50), req=True, create="req", update=True),
             F("email", string("Work email.", format="email"), req=True, create="req", update=True),
             F("department_id", integer("Department.", minimum=1), req=True, create="req", update=True),
             F("job_title", string("Job title.", maxLength=100), create="opt", update=True),
             F("employment_type", string("Contract type.", enum=["full_time", "part_time", "contractor", "intern"]), req=True, create="req"),
             F("start_date", string("First working day.", format="date"), req=True, create="req"),
             F("manager_id", integer("Line manager.", nullable=True), create="opt", update=True),
             F("emergency_contact", ref("Contact"), create="opt", update=True),
             F("annual_leave_days", integer("Leave entitlement.", minimum=0, maximum=60, default=30), create="opt"),
         ]},
        {"name": "Department", "plural": "departments", "param": "departmentId", "param_schema": {"type": "integer"},
         "ops": ["list", "create", "get", "update"], "shared": True,
         "fields": [
             F("id", integer("Department id.", readOnly=True), req=True, ro=True),
             F("name", string("Department name.", maxLength=80), req=True),
             F("cost_center", string("Cost center code.", pattern="^CC-[0-9]{4}$"), req=True),
             F("head_employee_id", integer("Head of department.", nullable=True)),
             F("location", string("Office location.", enum=["Dubai", "Abu Dhabi", "Sharjah", "Remote"])),
         ]},
        {"name": "LeaveRequest", "plural": "leave-requests", "param": "requestId", "param_schema": {"type": "string", "format": "uuid"},
         "ops": ["list", "create", "get"],
         "list_params": [("status", {"type": "string", "enum": ["pending", "approved", "rejected"]})],
         "actions": [("post", "approve", "Approve a leave request", "LeaveRequest")],
         "fields": [
             F("id", string("Request id.", format="uuid", readOnly=True), req=True, ro=True),
             F("employee_id", integer("Employee.", minimum=1), req=True, create="req"),
             F("type", string("Leave type.", enum=["annual", "sick", "unpaid", "parental"]), req=True, create="req"),
             F("from", string("First day.", format="date"), req=True, create="req"),
             F("to", string("Last day.", format="date"), req=True, create="req"),
             F("status", string("Approval status.", enum=["pending", "approved", "rejected"]), req=True),
             F("reason", string("Reason for leave.", maxLength=300), create="opt"),
         ]},
    ],
}

API_LOGISTICS = {
    "key": "logistics", "title": "SwiftParcel Logistics API", "version": "3.2.0",
    "server": "https://api.swiftparcel.example/v3", "auth": "apikey",
    "components": {
        "Location": obj([("depot_code", string("Depot code.", pattern="^[A-Z]{3}[0-9]{2}$")),
                         ("city", string("City.")),
                         ("country", string("ISO country code.", pattern="^[A-Z]{2}$")),
                         ("lat", number("Latitude.", minimum=-90, maximum=90)),
                         ("lng", number("Longitude.", minimum=-180, maximum=180))],
                        ["city", "country"]),
        "Dimensions": obj([("length_cm", integer("Length.", minimum=1)),
                           ("width_cm", integer("Width.", minimum=1)),
                           ("height_cm", integer("Height.", minimum=1))],
                          ["length_cm", "width_cm", "height_cm"]),
        "Parcel": obj([("parcel_id", string("Parcel id.", maxLength=20)),
                       ("weight_kg", number("Weight.", minimum=0, maximum=70)),
                       ("contents", string("Declared contents.", maxLength=200)),
                       ("dimensions", ref("Dimensions"))],
                      ["parcel_id", "weight_kg"]),
    },
    "resources": [
        {"name": "Shipment", "plural": "shipments", "param": "trackingNumber", "param_schema": {"type": "string", "pattern": "^SP[0-9]{10}$"},
         "ops": ["list", "create", "get", "update"],
         "list_params": [("status", {"type": "string", "enum": ["created", "in_transit", "out_for_delivery", "delivered", "returned"]}),
                         ("depot", {"type": "string"})],
         "actions": [("get", "events", "Tracking events", None)],
         "fields": [
             F("tracking_number", string("Tracking number.", pattern="^SP[0-9]{10}$", readOnly=True), req=True, ro=True),
             F("status", string("Shipment status.", enum=["created", "in_transit", "out_for_delivery", "delivered", "returned"]), req=True),
             F("origin", ref("Location"), req=True, create="req"),
             F("destination", ref("Location"), req=True, create="req", update=True),
             F("service_level", string("Service level.", enum=["standard", "express", "same_day"]), req=True, create="req"),
             F("parcels", array("Parcels in the shipment.", ref("Parcel"), minItems=1), req=True, create="req"),
             F("estimated_delivery", string("Estimated delivery time.", format="date-time", nullable=True)),
             F("cod_amount", number("Cash on delivery amount.", minimum=0), create="opt"),
             F("instructions", string("Delivery instructions.", maxLength=250), create="opt", update=True),
         ]},
        {"name": "Depot", "plural": "depots", "param": "depotCode", "param_schema": {"type": "string"},
         "ops": ["list", "get"], "public": ["list"],
         "fields": [
             F("code", string("Depot code.", pattern="^[A-Z]{3}[0-9]{2}$"), req=True),
             F("name", string("Depot name."), req=True),
             F("location", ref("Location"), req=True),
             F("capacity", integer("Parcels per day.", minimum=0)),
             F("opening_hours", string("Opening hours.")),
         ]},
    ],
    "health": True,
}

API_HELPDESK = {
    "key": "helpdesk", "title": "Helpline Support Tickets API", "version": "1.0.0",
    "server": "https://support.helpline.example/api/v1", "auth": "bearer_or_key",
    "components": {
        "Requester": obj([("name", string("Requester name.", maxLength=100)),
                          ("email", string("Requester email.", format="email")),
                          ("locale", string("Preferred language.", enum=["en", "ar", "hi", "ml"], default="en"))],
                         ["email"]),
    },
    "resources": [
        {"name": "Ticket", "plural": "tickets", "param": "ticketId", "param_schema": {"type": "integer", "minimum": 1},
         "ops": ["list", "create", "get", "update", "delete"],
         "list_params": [("priority", {"type": "string", "enum": ["low", "normal", "high", "urgent"]}),
                         ("assignee_id", {"type": "integer"})],
         "fields": [
             F("id", integer("Ticket number.", readOnly=True), req=True, ro=True),
             F("subject", string("Subject line.", maxLength=150), req=True, create="req", update=True),
             F("body", string("First message."), req=True, create="req"),
             F("priority", string("Priority.", enum=["low", "normal", "high", "urgent"], default="normal"), req=True, create="opt", update=True),
             F("status", string("Status.", enum=["open", "pending", "solved", "closed"]), req=True, update=True),
             F("requester", ref("Requester"), req=True, create="req"),
             F("assignee_id", integer("Agent id.", nullable=True), update=True),
             F("tags", array("Labels.", {"type": "string", "maxLength": 30}), create="opt", update=True),
             F("sla_due_at", string("SLA deadline.", format="date-time")),
         ]},
        {"name": "Macro", "plural": "macros", "param": "macroId", "param_schema": {"type": "string"},
         "ops": ["list", "create", "get"],
         "fields": [
             F("id", string("Macro id.", readOnly=True), req=True, ro=True),
             F("title", string("Macro title.", maxLength=80), req=True, create="req"),
             F("actions", array("Actions to apply.", {"type": "string", "enum": ["set_status", "set_priority", "add_tag", "reply"]}), req=True, create="req"),
             F("active", boolean("Enabled.", default=True), create="opt"),
         ]},
    ],
}

APIS = [API_SHOP, API_BANK, API_HR, API_LOGISTICS, API_HELPDESK]

ERROR = obj([("code", string("Machine-readable error code.")),
             ("message", string("Human-readable message.")),
             ("details", array("Field errors.", obj([("field", string("Field name.")), ("issue", string("What is wrong."))], ["field", "issue"])))],
            ["code", "message"])


# ----------------------------------------------------------------------------- builder
class Built:
    """A base spec plus what the generator knows about it (operations, where each component is used)."""

    def __init__(self, api):
        self.api = api
        self.ops = []          # dicts: method, path, base, kind, security ('inherit'|'public'|'own'), resource
        self.sites = []        # (component, base, prefix, side)
        self.spec = self._build()
        self.usages = self._expand_usages()

    def _site(self, comp, base, prefix, side):
        self.sites.append((comp, base, prefix, side))

    def _err(self, base, code, desc):
        self._site("Error", f"{base} response {code}", "", "response")
        return {"description": desc, "content": {"application/json": {"schema": ref("Error")}}}

    def _build(self):
        api = self.api
        spec = {"openapi": "3.0.3",
                "info": {"title": api["title"], "version": api["version"],
                         "description": f"{api['title']} for partner integrations."},
                "servers": [{"url": api["server"]}],
                "tags": [{"name": r["plural"], "description": f"{r['name']} operations"} for r in api["resources"]],
                "paths": {}, "components": {"schemas": {}, "securitySchemes": {}}}
        auth = api["auth"]
        sch = spec["components"]["securitySchemes"]
        if auth in ("bearer", "bearer_or_key"):
            sch["bearerAuth"] = {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
            spec["security"] = [{"bearerAuth": []}]
        if auth in ("apikey", "bearer_or_key"):
            sch["apiKeyAuth"] = {"type": "apiKey", "in": "header", "name": "X-API-Key"}
            spec["security"] = [{"apiKeyAuth": []}] if auth == "apikey" else [{"bearerAuth": []}, {"apiKeyAuth": []}]
        if auth == "oauth2":
            scopes = {}
            for r in api["resources"]:
                scopes[f"{r['scope']}:read"] = f"Read {r['scope']}"
                scopes[f"{r['scope']}:write"] = f"Create and change {r['scope']}"
            sch["oauth2"] = {"type": "oauth2", "flows": {"clientCredentials": {
                "tokenUrl": api["server"].split("/api")[0] + "/oauth/token", "scopes": scopes}}}
        schemas = spec["components"]["schemas"]
        for name, s in api["components"].items():
            schemas[name] = copy.deepcopy(s)
        schemas["Error"] = copy.deepcopy(ERROR)
        for r in api["resources"]:
            self._resource(spec, r)
        if api.get("health"):
            spec["paths"]["/health"] = {"get": {"operationId": "getHealth", "summary": "Health check", "security": [],
                                                "responses": {"200": {"description": "Service is up", "content": {"application/json": {"schema": obj([("status", string("Always ok.", enum=["ok"]))], ["status"])}}}}}}
            self.ops.append({"method": "GET", "path": "/health", "base": "GET /health", "kind": "health", "security": "public", "resource": None})
        return spec

    def _resource(self, spec, r):
        api = self.api
        name, plural = r["name"], r["plural"]
        schemas = spec["components"]["schemas"]
        fields = r["fields"]
        res = {"type": "object", "description": f"A {name.lower()}.",
               "required": [f["name"] for f in fields if f["req"]],
               "properties": {f["name"]: copy.deepcopy(f["schema"]) for f in fields}}
        schemas[name] = res
        shared = r.get("shared")
        create_name = name if shared else f"{name}Create"
        update_name = name if shared else f"{name}Update"
        if not shared:
            cf = [f for f in fields if f["create"]]
            schemas[create_name] = {"type": "object", "required": [f["name"] for f in cf if f["create"] == "req"],
                                    "properties": {f["name"]: copy.deepcopy(f["schema"]) for f in cf}}
            if not schemas[create_name]["required"]:
                del schemas[create_name]["required"]
            if "update" in r["ops"]:
                uf = [f for f in fields if f["update"]]
                schemas[update_name] = {"type": "object", "properties": {f["name"]: copy.deepcopy(f["schema"]) for f in uf}}
        coll = f"/{plural}"
        item = f"/{plural}/{{{r['param']}}}"
        pid = {"name": r["param"], "in": "path", "required": True, "schema": copy.deepcopy(r["param_schema"])}
        public = r.get("public", [])
        paths = spec["paths"]

        def op(method, path, kind, operation):
            base = f"{method.upper()} {path}"
            if api["auth"] == "oauth2":
                write = method in ("post", "put", "patch", "delete")
                operation["security"] = [{"oauth2": [f"{r['scope']}:{'write' if write else 'read'}"]}]
                sec = "own"
            elif kind in public:
                operation["security"] = []
                sec = "public"
            else:
                sec = "inherit"
            paths.setdefault(path, {})[method] = operation
            self.ops.append({"method": method.upper(), "path": path, "base": base, "kind": kind, "security": sec, "resource": name})
            return base

        cap = name[0].lower() + name[1:]
        if "list" in r["ops"]:
            params = [{"name": "limit", "in": "query", "description": "Page size.",
                       "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                      {"name": "cursor", "in": "query", "description": "Opaque cursor from the previous page.", "schema": {"type": "string"}}]
            for pname, pschema in r.get("list_params", []):
                params.append({"name": pname, "in": "query", "description": f"Filter by {pname}.", "schema": copy.deepcopy(pschema)})
            base = f"GET {coll}"
            wrapper = {"type": "object", "required": ["data"],
                       "properties": {"data": {"type": "array", "items": ref(name)},
                                      "next_cursor": {"type": "string", "nullable": True, "description": "Cursor for the next page."}}}
            self._site(name, f"{base} response 200", ".data[]", "response")
            op("get", coll, "list", {"operationId": f"list{name}s", "summary": f"List {plural}", "tags": [plural],
                                     "parameters": params,
                                     "responses": {"200": {"description": f"A page of {plural}",
                                                           "headers": {"X-Total-Count": {"description": "Total matching items.", "schema": {"type": "integer"}}},
                                                           "content": {"application/json": {"schema": wrapper}}},
                                                   "400": self._err(base, "400", "Invalid filter")}})
        if "create" in r["ops"]:
            base = f"POST {coll}"
            params = []
            if r.get("create_header"):
                params.append({"name": r["create_header"], "in": "header", "required": True,
                               "description": "Unique key so retries do not create duplicates.", "schema": {"type": "string", "maxLength": 64}})
            self._site(create_name, f"{base} request body", "", "request")
            self._site(name, f"{base} response 201", "", "response")
            o = {"operationId": f"create{name}", "summary": f"Create a {name.lower()}", "tags": [plural],
                 "requestBody": {"required": True, "content": {"application/json": {"schema": ref(create_name)}}},
                 "responses": {"201": {"description": "Created",
                                       "headers": {"Location": {"description": "URL of the new resource.", "schema": {"type": "string"}}},
                                       "content": {"application/json": {"schema": ref(name)}}},
                               "400": self._err(base, "400", "Validation failed")}}
            if params:
                o["parameters"] = params
            op("post", coll, "create", o)
        if "get" in r["ops"]:
            base = f"GET {item}"
            self._site(name, f"{base} response 200", "", "response")
            op("get", item, "get", {"operationId": f"get{name}", "summary": f"Get a {name.lower()}", "tags": [plural],
                                    "parameters": [copy.deepcopy(pid)],
                                    "responses": {"200": {"description": f"The {name.lower()}", "content": {"application/json": {"schema": ref(name)}}},
                                                  "404": self._err(base, "404", "Not found")}})
        if "update" in r["ops"]:
            base = f"PATCH {item}"
            self._site(update_name, f"{base} request body", "", "request")
            self._site(name, f"{base} response 200", "", "response")
            op("patch", item, "update", {"operationId": f"update{name}", "summary": f"Update a {name.lower()}", "tags": [plural],
                                         "parameters": [copy.deepcopy(pid)],
                                         "requestBody": {"content": {"application/json": {"schema": ref(update_name)}}},
                                         "responses": {"200": {"description": "Updated", "content": {"application/json": {"schema": ref(name)}}},
                                                       "400": self._err(base, "400", "Validation failed"),
                                                       "404": self._err(base, "404", "Not found")}})
        if "delete" in r["ops"]:
            base = f"DELETE {item}"
            op("delete", item, "delete", {"operationId": f"delete{name}", "summary": f"Delete a {name.lower()}", "tags": [plural],
                                          "parameters": [copy.deepcopy(pid)],
                                          "responses": {"204": {"description": "Deleted"},
                                                        "404": self._err(base, "404", "Not found")}})
        for method, action, summary, out in r.get("actions", []):
            path = f"{item}/{action}"
            base = f"{method.upper()} {path}"
            if out:
                self._site(out, f"{base} response 200", "", "response")
                schema = ref(out)
            else:
                schema = {"type": "array", "items": obj([("at", string("Event time.", format="date-time")),
                                                         ("code", string("Event code.", enum=["picked_up", "arrived", "departed", "delivered"])),
                                                         ("location", string("Where it happened."))], ["at", "code"])}
            o = {"operationId": f"{action}{name}", "summary": summary, "tags": [plural],
                 "parameters": [copy.deepcopy(pid)],
                 "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": schema}}},
                               "404": self._err(base, "404", "Not found")}}
            if method == "post":
                o["requestBody"] = {"required": False, "content": {"application/json": {"schema": obj([("reason", string("Why.", maxLength=200))], [])}}}
            op(method, path, f"action:{action}", o)

    def _expand_usages(self):
        schemas = self.spec["components"]["schemas"]
        usages = {}
        todo = list(self.sites)
        while todo:
            comp, base, prefix, side = todo.pop(0)
            usages.setdefault(comp, []).append((base, prefix, side))
            for fname, fs in schemas[comp].get("properties", {}).items():
                hidden = "readOnly" if side == "request" else "writeOnly"
                if fs.get(hidden):
                    continue
                if "$ref" in fs:
                    todo.append((fs["$ref"].rsplit("/", 1)[1], base, f"{prefix}.{fname}", side))
                elif fs.get("type") == "array" and "$ref" in fs.get("items", {}):
                    todo.append((fs["items"]["$ref"].rsplit("/", 1)[1], base, f"{prefix}.{fname}[]", side))
        return usages


# ----------------------------------------------------------------------------- mutations
def lab(rule, sev, loc, keep=False):
    d = {"rule": rule, "severity": sev, "location": loc}
    if keep:
        d["_keep"] = True   # not dropped by this mutation's own drop prefix
    return d


def at(base, path):
    return f"{base} {path}" if path else base


class Ctx:
    def __init__(self, built, spec, rng):
        self.b = built
        self.spec = spec
        self.rng = rng
        self.taken = set()
        self.removed_ops = set()
        self.renamed = {}      # old path -> new path
        self.names = []

    def schemas(self):
        return self.spec["components"]["schemas"]

    def claim(self, targets):
        if self.taken & targets:
            return False
        self.taken |= targets
        return True

    def exists(self, op):
        return op["method"].lower() in self.spec["paths"].get(op["path"], {})

    def op_obj(self, op):
        return self.spec["paths"][op["path"]][op["method"].lower()]


def field_labels(ctx, comp, field, req_rule, resp_rule, flags=None):
    """Label a change to component.field at every usage. flags: the field's schema (for readOnly/writeOnly)."""
    flags = flags or ctx.schemas()[comp].get("properties", {}).get(field, {})
    out = []
    for base, prefix, side in ctx.b.usages.get(comp, []):
        if side == "request" and req_rule and not flags.get("readOnly"):
            out.append(lab(req_rule[0], req_rule[1], at(base, f"{prefix}.{field}")))
        if side == "response" and resp_rule and not flags.get("writeOnly"):
            out.append(lab(resp_rule[0], resp_rule[1], at(base, f"{prefix}.{field}")))
    return out


def scalar_fields(ctx, comp, pred=lambda name, s, comp: True):
    props = ctx.schemas()[comp].get("properties", {})
    return [(n, s) for n, s in props.items() if "$ref" not in s and s.get("type") in ("string", "integer", "number", "boolean") and pred(n, s, comp)]


def pick_field(ctx, pred, comps=None, sides=None):
    comps = comps or sorted(ctx.b.usages)
    cands = []
    for c in comps:
        if sides and not any(u[2] in sides for u in ctx.b.usages.get(c, [])):
            continue
        for n, s in scalar_fields(ctx, c, pred):
            if f"field:{c}.{n}" not in ctx.taken:
                cands.append((c, n, s))
    if not cands:
        return None
    return ctx.rng.choice(cands)


def resp_only_comps(ctx):
    return [c for c, us in sorted(ctx.b.usages.items()) if all(u[2] == "response" for u in us)]


def req_comps(ctx):
    return [c for c, us in sorted(ctx.b.usages.items()) if any(u[2] == "request" for u in us)]


def mut_remove_field(ctx):
    pick = pick_field(ctx, lambda n, s, c: True)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    sch = ctx.schemas()[c]
    del sch["properties"][n]
    if n in sch.get("required", []):
        sch["required"].remove(n)
        if not sch["required"]:
            del sch["required"]
    return field_labels(ctx, c, n, ("request-property-removed", P), ("response-property-removed", B), s)


def _new_field_name(ctx, c):
    for cand in ("loyalty_tier", "external_ref", "channel", "region_code", "priority_score", "metadata_version", "source_system"):
        if cand not in ctx.schemas()[c].get("properties", {}):
            return cand
    return None


def mut_add_field(ctx, required):
    comps = req_comps(ctx) if required else sorted(ctx.b.usages)
    comps = [c for c in comps if f"addfield:{c}" not in ctx.taken and c != "Error"] or comps
    c = ctx.rng.choice(comps)
    n = _new_field_name(ctx, c)
    if not n or not ctx.claim({f"addfield:{c}", f"field:{c}.{n}"}):
        return None
    sch = ctx.schemas()[c]
    sch.setdefault("properties", {})[n] = string(f"New field {n}.", maxLength=40)
    if required:
        sch.setdefault("required", []).append(n)
        return field_labels(ctx, c, n, ("request-property-added-required", B), ("response-property-added", S), {})
    return field_labels(ctx, c, n, ("request-property-added-optional", S), ("response-property-added", S), {})


def mut_type_change(ctx):
    pick = pick_field(ctx, lambda n, s, c: s.get("type") in ("string", "number", "integer"))
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    new_type = {"string": "integer", "number": "string", "integer": "string"}[s["type"]]
    new = {"type": new_type, "description": s.get("description")}
    for k in ("readOnly", "writeOnly"):
        if k in s:
            new[k] = s[k]
    ctx.schemas()[c]["properties"][n] = new
    return field_labels(ctx, c, n, ("type-changed", B), ("type-changed", B), s)


def mut_required(ctx, make_required):
    def pred(n, s, c):
        req = n in ctx.schemas()[c].get("required", [])
        return (not req) if make_required else req
    pick = pick_field(ctx, pred)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    sch = ctx.schemas()[c]
    if make_required:
        sch.setdefault("required", []).append(n)
        return field_labels(ctx, c, n, ("request-property-became-required", B), ("response-property-became-required", S), s)
    sch["required"].remove(n)
    if not sch["required"]:
        del sch["required"]
    return field_labels(ctx, c, n, ("request-property-became-optional", S), ("response-property-became-optional", B), s)


def mut_enum(ctx, narrow):
    pick = pick_field(ctx, lambda n, s, c: isinstance(s.get("enum"), list) and len(s["enum"]) >= 3 and s.get("default") is None)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    if narrow:
        fs["enum"] = [v for v in fs["enum"] if v != fs["enum"][-1]]
        return field_labels(ctx, c, n, ("request-enum-value-removed", B), ("response-enum-value-removed", S), s)
    fs["enum"] = fs["enum"] + ["other"]
    return field_labels(ctx, c, n, ("request-enum-value-added", S), ("response-enum-value-added", P), s)


def mut_format(ctx):
    pick = pick_field(ctx, lambda n, s, c: s.get("format") in ("date", "date-time", "double", "email"))
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    fs["format"] = {"date": "date-time", "date-time": "date", "double": "float", "email": "idn-email"}[s["format"]]
    return field_labels(ctx, c, n, ("request-format-changed", B), ("response-format-changed", P), s)


def mut_constraint(ctx, tighten):
    pick = pick_field(ctx, lambda n, s, c: "maxLength" in s or "maximum" in s)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    k = "maxLength" if "maxLength" in fs else "maximum"
    fs[k] = max(1, fs[k] // 2) if tighten else fs[k] * 2
    if tighten:
        return field_labels(ctx, c, n, ("request-constraint-tightened", B), ("response-constraint-tightened", S), s)
    return field_labels(ctx, c, n, ("request-constraint-relaxed", S), ("response-constraint-relaxed", P), s)


def mut_pattern_added(ctx):
    pick = pick_field(ctx, lambda n, s, c: s.get("type") == "string" and "pattern" not in s and "enum" not in s and "format" not in s)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    ctx.schemas()[c]["properties"][n]["pattern"] = "^[A-Za-z0-9 .,'-]*$"
    return field_labels(ctx, c, n, ("request-constraint-tightened", B), ("response-constraint-tightened", S), s)


def mut_nullable(ctx, make_nullable):
    pick = pick_field(ctx, lambda n, s, c: bool(s.get("nullable")) != make_nullable)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    if make_nullable:
        fs["nullable"] = True
        return field_labels(ctx, c, n, ("request-became-nullable", S), ("response-became-nullable", B), s)
    del fs["nullable"]
    return field_labels(ctx, c, n, ("request-became-non-nullable", B), ("response-became-non-nullable", S), s)


def mut_default(ctx):
    pick = pick_field(ctx, lambda n, s, c: "default" in s)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    d = fs["default"]
    if isinstance(d, bool):
        fs["default"] = not d
    elif isinstance(d, int):
        fs["default"] = d + 5
    elif "enum" in fs:
        fs["default"] = [v for v in fs["enum"] if v != d][0]
    else:
        fs["default"] = d + "x"
    return field_labels(ctx, c, n, ("default-changed", P), ("default-changed", P), s)


def mut_field_docs(ctx):
    pick = pick_field(ctx, lambda n, s, c: "description" in s)
    if not pick:
        return None
    c, n, s = pick
    ctx.claim({f"field:{c}.{n}"})
    ctx.schemas()[c]["properties"][n]["description"] = s["description"].rstrip(".") + " (see the integration guide)."
    return field_labels(ctx, c, n, ("docs-changed", S), ("docs-changed", S), s)


def pick_op(ctx, pred, extra=lambda op: set()):
    cands = [op for op in ctx.b.ops if ctx.exists(op) and not (ctx.taken & {f"op:{op['base']}", f"path:{op['path']}"}) and pred(op) and not (ctx.taken & ({f"op:{op['base']}", f"path:{op['path']}"} | extra(op)))]
    return ctx.rng.choice(cands) if cands else None


def mut_remove_op(ctx):
    op = pick_op(ctx, lambda o: o["kind"] not in ("health",))
    if not op:
        return None
    ctx.claim({f"op:{op['base']}"})
    del ctx.spec["paths"][op["path"]][op["method"].lower()]
    if not any(k in ctx.spec["paths"][op["path"]] for k in ("get", "post", "put", "patch", "delete")):
        del ctx.spec["paths"][op["path"]]
    ctx.removed_ops.add(op["base"])
    return [lab("operation-removed", B, op["base"])]


def mut_add_op(ctx):
    items = sorted({(op["path"], op["resource"]) for op in ctx.b.ops if op["kind"] == "get"})
    items = [(p, r) for p, r in items if f"path:{p}/history" not in ctx.taken and f"path:{p}" not in ctx.taken]
    if not items:
        return None
    path, res = ctx.rng.choice(items)
    newp = f"{path}/history"
    ctx.claim({f"path:{newp}", f"path:{path}"})
    pname = path.split("{")[1].rstrip("}")
    get_op = ctx.spec["paths"][path]["get"]
    ctx.spec["paths"][newp] = {"get": {"operationId": f"get{res}History", "summary": f"Change history of a {res.lower()}",
                                       "parameters": copy.deepcopy(get_op["parameters"]),
                                       "responses": {"200": {"description": "History entries", "content": {"application/json": {"schema": {
                                           "type": "array", "items": obj([("at", string("When.", format="date-time")), ("change", string("What changed."))], ["at"])}}}}}}}
    if "security" in get_op:
        ctx.spec["paths"][newp]["get"]["security"] = copy.deepcopy(get_op["security"])
    return [lab("operation-added", S, f"GET {newp}")]


def list_ops(ctx):
    return lambda o: o["kind"] == "list"


def mut_add_param(ctx, required):
    op = pick_op(ctx, lambda o: o["kind"] == "list", lambda o: {f"params:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"params:{op['base']}"})
    name = "region" if required else "sort"
    p = {"name": name, "in": "query", "description": f"{name} filter.", "schema": {"type": "string"}}
    if required:
        p["required"] = True
    ctx.op_obj(op)["parameters"].append(p)
    if required:
        return [lab("request-parameter-added-required", B, f"{op['base']} parameter query.{name}")]
    return [lab("request-parameter-added-optional", S, f"{op['base']} parameter query.{name}")]


def _pick_list_param(ctx, pred):
    op = pick_op(ctx, lambda o: o["kind"] == "list", lambda o: {f"params:{o['base']}"})
    if not op:
        return None, None
    params = [p for p in ctx.op_obj(op)["parameters"] if pred(p)]
    if not params:
        return None, None
    ctx.claim({f"params:{op['base']}"})
    return op, ctx.rng.choice(params)


def mut_param_required(ctx):
    op, p = _pick_list_param(ctx, lambda p: not p.get("required") and p["name"] != "limit")
    if not op:
        return None
    p["required"] = True
    return [lab("request-parameter-became-required", B, f"{op['base']} parameter query.{p['name']}")]


def mut_remove_param(ctx):
    op, p = _pick_list_param(ctx, lambda p: p["name"] != "limit")
    if not op:
        return None
    ctx.op_obj(op)["parameters"].remove(p)
    return [lab("request-parameter-removed", P, f"{op['base']} parameter query.{p['name']}")]


def mut_param_enum(ctx, narrow):
    op, p = _pick_list_param(ctx, lambda p: len(p["schema"].get("enum", [])) >= 3)
    if not op:
        return None
    loc = f"{op['base']} parameter query.{p['name']}"
    if narrow:
        p["schema"]["enum"] = p["schema"]["enum"][:-1]
        return [lab("request-enum-value-removed", B, loc)]
    p["schema"]["enum"] = p["schema"]["enum"] + ["archived"]
    return [lab("request-enum-value-added", S, loc)]


def mut_limit(ctx, kind):
    op, p = _pick_list_param(ctx, lambda p: p["name"] == "limit")
    if not op:
        return None
    loc = f"{op['base']} parameter query.limit"
    if kind == "tighten":
        p["schema"]["maximum"] = 50
        return [lab("request-constraint-tightened", B, loc)]
    if kind == "relax":
        p["schema"]["maximum"] = 500
        return [lab("request-constraint-relaxed", S, loc)]
    p["schema"]["default"] = 50
    return [lab("default-changed", P, loc)]


def mut_param_docs(ctx):
    op, p = _pick_list_param(ctx, lambda p: "description" in p)
    if not op:
        return None
    p["description"] = p["description"].rstrip(".") + ", see the paging guide."
    return [lab("docs-changed", S, f"{op['base']} parameter query.{p['name']}")]


def mut_security_added(ctx):
    op = pick_op(ctx, lambda o: o["security"] == "public" and "security" in ctx.spec, lambda o: {"global-security"})
    if not op:
        return None
    ctx.claim({f"op:{op['base']}", "global-security"})
    del ctx.op_obj(op)["security"]
    return [lab("security-added", B, f"{op['base']} security")]


def mut_security_removed(ctx):
    op = pick_op(ctx, lambda o: o["security"] in ("inherit", "own"), lambda o: {"global-security"})
    if not op:
        return None
    ctx.claim({f"op:{op['base']}", "global-security"})
    ctx.op_obj(op)["security"] = []
    return [lab("security-removed", S, f"{op['base']} security")]


def _inheriting(ctx):
    return [op for op in ctx.b.ops if op["security"] == "inherit"]


def mut_global_switch(ctx):
    if ctx.b.api["auth"] not in ("bearer", "apikey") or not ctx.claim({"global-security"}):
        return None
    sch = ctx.spec["components"]["securitySchemes"]
    if "bearerAuth" in sch and "apiKeyAuth" not in sch:
        sch["apiKeyAuth"] = {"type": "apiKey", "in": "header", "name": "X-API-Key"}
        ctx.spec["security"] = [{"apiKeyAuth": []}]
    else:
        sch["bearerAuth"] = {"type": "http", "scheme": "bearer"}
        ctx.spec["security"] = [{"bearerAuth": []}]
    return [lab("security-changed", B, f"{op['base']} security") for op in _inheriting(ctx)]


def mut_global_alternative(ctx):
    if ctx.b.api["auth"] not in ("bearer", "apikey") or not ctx.claim({"global-security"}):
        return None
    sch = ctx.spec["components"]["securitySchemes"]
    if "apiKeyAuth" not in sch:
        sch["apiKeyAuth"] = {"type": "apiKey", "in": "header", "name": "X-API-Key"}
        ctx.spec["security"] = ctx.spec["security"] + [{"apiKeyAuth": []}]
    else:
        sch["bearerAuth"] = {"type": "http", "scheme": "bearer"}
        ctx.spec["security"] = ctx.spec["security"] + [{"bearerAuth": []}]
    return [lab("security-relaxed", S, f"{op['base']} security") for op in _inheriting(ctx)]


def mut_scope_added(ctx):
    op = pick_op(ctx, lambda o: o["security"] == "own", lambda o: {"global-security"})
    if not op:
        return None
    ctx.claim({f"op:{op['base']}", "global-security"})
    sec = ctx.op_obj(op)["security"][0]["oauth2"]
    extra = sec[0].replace(":read", ":write") if sec[0].endswith(":read") else sec[0].replace(":write", ":read")
    sec.append(extra)
    return [lab("security-changed", B, f"{op['base']} security")]


def mut_scheme_changed(ctx):
    sch = ctx.spec["components"]["securitySchemes"]
    if "apiKeyAuth" not in sch or not ctx.claim({"global-security"}):
        return None
    sch["apiKeyAuth"]["name"] = "X-Partner-Token"
    return [lab("security-scheme-changed", B, "securityScheme apiKeyAuth")]


def mut_rename_path_param(ctx):
    paths = sorted({op["path"] for op in ctx.b.ops if op["path"].endswith("}")})
    paths = [p for p in paths if not (ctx.taken & ({f"path:{p}"} | {f"op:{o['base']}" for o in ctx.b.ops if o["path"] == p}))]
    if not paths:
        return None
    path = ctx.rng.choice(paths)
    ops = [o for o in ctx.b.ops if o["path"] == path]
    ctx.claim({f"path:{path}"} | {f"op:{o['base']}" for o in ops})
    old = path.rsplit("{", 1)[1].rstrip("}")
    new = "id" if old != "id" else "itemId"
    newp = path.replace("{" + old + "}", "{" + new + "}")
    item = ctx.spec["paths"].pop(path)
    for m, o in item.items():
        for p in o.get("parameters", []):
            if p.get("in") == "path" and p["name"] == old:
                p["name"] = new
    ctx.spec["paths"][newp] = item
    ctx.renamed[path] = newp
    return [lab("path-parameter-renamed", P, f"{o['method']} {newp}") for o in ops]


def mut_status_change(ctx):
    op = pick_op(ctx, lambda o: o["kind"].startswith("action:") or o["kind"] == "update", lambda o: {f"responses:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"responses:{op['base']}"})
    resp = ctx.op_obj(op)["responses"]
    newcode = "202" if op["kind"].startswith("action:") else "201"
    resp[newcode] = resp.pop("200")
    # the usage map must not label anything under the removed 200 any more
    ctx.drop_prefixes = getattr(ctx, "drop_prefixes", set()) | {f"{op['base']} response 200 "}
    return [lab("response-status-removed", B, f"{op['base']} response 200", True),
            lab("response-success-status-added", P, f"{op['base']} response {newcode}", True)]


def mut_error_status(ctx, add):
    op = pick_op(ctx, lambda o: "404" in ctx.op_obj(o)["responses"] if not add else True, lambda o: {f"responses:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"responses:{op['base']}"})
    resp = ctx.op_obj(op)["responses"]
    if add:
        code = "429" if "429" not in resp else "503"
        resp[code] = {"description": "Too many requests" if code == "429" else "Unavailable"}
        return [lab("response-error-status-added", S, f"{op['base']} response {code}")]
    del resp["404"]
    ctx.drop_prefixes = getattr(ctx, "drop_prefixes", set()) | {f"{op['base']} response 404 "}
    return [lab("response-error-status-removed", S, f"{op['base']} response 404", True)]


def mut_media_type(ctx, kind):
    if kind == "resp-add":
        op = pick_op(ctx, lambda o: o["kind"] == "list", lambda o: {f"responses:{o['base']}"})
        if not op:
            return None
        ctx.claim({f"responses:{op['base']}"})
        ctx.op_obj(op)["responses"]["200"]["content"]["text/csv"] = {"schema": {"type": "string"}}
        return [lab("response-media-type-added", S, f"{op['base']} response 200 [text/csv]")]
    if kind == "resp-remove":
        op = pick_op(ctx, lambda o: o["kind"] == "get", lambda o: {f"responses:{o['base']}"})
        if not op:
            return None
        ctx.claim({f"responses:{op['base']}"})
        r = ctx.op_obj(op)["responses"]["200"]
        r["content"] = {"application/xml": r["content"].pop("application/json")}
        ctx.drop_prefixes = getattr(ctx, "drop_prefixes", set()) | {f"{op['base']} response 200 "}
        return [lab("response-media-type-removed", B, f"{op['base']} response 200 [application/json]", True),
                lab("response-media-type-added", S, f"{op['base']} response 200 [application/xml]", True)]
    op = pick_op(ctx, lambda o: o["kind"] == "create", lambda o: {f"body:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"body:{op['base']}"})
    content = ctx.op_obj(op)["requestBody"]["content"]
    if kind == "req-add":
        content["application/x-www-form-urlencoded"] = copy.deepcopy(content["application/json"])
        return [lab("request-media-type-added", S, f"{op['base']} request body [application/x-www-form-urlencoded]")]
    ctx.op_obj(op)["requestBody"]["content"] = {"multipart/form-data": content.pop("application/json")}
    ctx.drop_prefixes = getattr(ctx, "drop_prefixes", set()) | {f"{op['base']} request body "}
    return [lab("request-media-type-removed", B, f"{op['base']} request body [application/json]", True),
            lab("request-media-type-added", S, f"{op['base']} request body [multipart/form-data]", True)]


def mut_op_meta(ctx, kind):
    op = pick_op(ctx, lambda o: True, lambda o: {f"meta:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"meta:{op['base']}"})
    o = ctx.op_obj(op)
    if kind == "opid":
        o["operationId"] = o["operationId"] + "V2"
        return [lab("operation-id-changed", P, op["base"])]
    if kind == "deprecated":
        o["deprecated"] = True
        return [lab("operation-deprecated", S, op["base"])]
    o["summary"] = o["summary"] + " (paginated)" if kind == "summary" else o["summary"]
    o["description"] = f"{o['summary']}. Requires a valid partner contract."
    return [lab("docs-changed", S, op["base"])]


def mut_header(ctx, add):
    op = pick_op(ctx, lambda o: o["kind"] in ("list", "create"), lambda o: {f"responses:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"responses:{op['base']}"})
    code = "200" if op["kind"] == "list" else "201"
    hdrs = ctx.op_obj(op)["responses"][code]["headers"]
    if add:
        hdrs["X-RateLimit-Remaining"] = {"description": "Requests left in this window.", "schema": {"type": "integer"}}
        return [lab("response-header-added", S, f"{op['base']} response {code} header X-RateLimit-Remaining")]
    name = next(iter(hdrs))
    del hdrs[name]
    return [lab("response-header-removed", P, f"{op['base']} response {code} header {name}")]


def mut_body_required(ctx, required):
    if required:
        op = pick_op(ctx, lambda o: o["kind"] == "update", lambda o: {f"body:{o['base']}"})
    else:
        op = pick_op(ctx, lambda o: o["kind"] == "create", lambda o: {f"body:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"body:{op['base']}"})
    body = ctx.op_obj(op)["requestBody"]
    body["required"] = required
    rule = "request-body-became-required" if required else "request-body-became-optional"
    return [lab(rule, B if required else S, f"{op['base']} request body")]


def mut_body_added(ctx):
    op = pick_op(ctx, lambda o: o["kind"] == "delete", lambda o: {f"body:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"body:{op['base']}"})
    ctx.op_obj(op)["requestBody"] = {"required": False, "content": {"application/json": {"schema": obj([("reason", string("Audit reason."))], [])}}}
    return [lab("request-body-added-optional", S, f"{op['base']} request body")]


def mut_servers(ctx):
    if not ctx.claim({"servers"}):
        return None
    ctx.spec["servers"] = [{"url": ctx.spec["servers"][0]["url"].replace("https://", "https://eu-")}]
    return [lab("servers-changed", P, "servers")]


def mut_info_docs(ctx):
    if not ctx.claim({"info"}):
        return None
    ctx.spec["info"]["description"] = ctx.spec["info"]["description"] + " Rate limits apply."
    return [lab("docs-changed", S, "info")]


def mut_response_docs(ctx):
    op = pick_op(ctx, lambda o: True, lambda o: {f"responses:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"responses:{op['base']}"})
    resp = ctx.op_obj(op)["responses"]
    code = next(iter(resp))
    resp[code]["description"] = resp[code]["description"] + " (cached for 60 seconds)"
    return [lab("docs-changed", S, f"{op['base']} response {code}")]


def mut_wrapper_field(ctx):
    op = pick_op(ctx, lambda o: o["kind"] == "list", lambda o: {f"responses:{o['base']}"})
    if not op:
        return None
    ctx.claim({f"responses:{op['base']}"})
    del ctx.op_obj(op)["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["next_cursor"]
    return [lab("response-property-removed", B, f"{op['base']} response 200 .next_cursor")]


def mut_array_items_type(ctx):
    cands = [(c, n) for c in sorted(ctx.b.usages) for n, s in ctx.schemas()[c].get("properties", {}).items()
             if s.get("type") == "array" and s.get("items", {}).get("type") == "string" and f"field:{c}.{n}" not in ctx.taken]
    if not cands:
        return None
    c, n = ctx.rng.choice(cands)
    ctx.claim({f"field:{c}.{n}"})
    fs = ctx.schemas()[c]["properties"][n]
    fs["items"] = {"type": "integer"}
    out = []
    for base, prefix, side in ctx.b.usages[c]:
        out.append(lab("type-changed", B, at(base, f"{prefix}.{n}[]")))
    return out


MUTATIONS = {
    "remove_field": mut_remove_field,
    "add_optional_field": lambda c: mut_add_field(c, False),
    "add_required_field": lambda c: mut_add_field(c, True),
    "type_change": mut_type_change,
    "make_required": lambda c: mut_required(c, True),
    "make_optional": lambda c: mut_required(c, False),
    "enum_narrow": lambda c: mut_enum(c, True),
    "enum_widen": lambda c: mut_enum(c, False),
    "format_change": mut_format,
    "constraint_tighten": lambda c: mut_constraint(c, True),
    "constraint_relax": lambda c: mut_constraint(c, False),
    "pattern_added": mut_pattern_added,
    "make_nullable": lambda c: mut_nullable(c, True),
    "make_non_nullable": lambda c: mut_nullable(c, False),
    "default_change": mut_default,
    "remove_operation": mut_remove_op,
    "add_operation": mut_add_op,
    "add_required_param": lambda c: mut_add_param(c, True),
    "add_optional_param": lambda c: mut_add_param(c, False),
    "param_required": mut_param_required,
    "remove_param": mut_remove_param,
    "param_enum_narrow": lambda c: mut_param_enum(c, True),
    "param_enum_widen": lambda c: mut_param_enum(c, False),
    "limit_tighten": lambda c: mut_limit(c, "tighten"),
    "limit_relax": lambda c: mut_limit(c, "relax"),
    "param_default": lambda c: mut_limit(c, "default"),
    "security_added": mut_security_added,
    "security_removed": mut_security_removed,
    "global_auth_switch": mut_global_switch,
    "global_auth_alternative": mut_global_alternative,
    "scope_added": mut_scope_added,
    "scheme_changed": mut_scheme_changed,
    "rename_path_param": mut_rename_path_param,
    "status_change": mut_status_change,
    "error_status_added": lambda c: mut_error_status(c, True),
    "error_status_removed": lambda c: mut_error_status(c, False),
    "resp_media_added": lambda c: mut_media_type(c, "resp-add"),
    "resp_media_removed": lambda c: mut_media_type(c, "resp-remove"),
    "req_media_added": lambda c: mut_media_type(c, "req-add"),
    "req_media_removed": lambda c: mut_media_type(c, "req-remove"),
    "operation_id_changed": lambda c: mut_op_meta(c, "opid"),
    "deprecated": lambda c: mut_op_meta(c, "deprecated"),
    "header_added": lambda c: mut_header(c, True),
    "header_removed": lambda c: mut_header(c, False),
    "body_became_required": lambda c: mut_body_required(c, True),
    "body_became_optional": lambda c: mut_body_required(c, False),
    "body_added": mut_body_added,
    "servers_changed": mut_servers,
    "wrapper_field_removed": mut_wrapper_field,
    "array_items_type": mut_array_items_type,
}
DOC_MUTATIONS = {
    "field_docs": mut_field_docs,
    "param_docs": mut_param_docs,
    "op_docs": lambda c: mut_op_meta(c, "summary"),
    "info_docs": mut_info_docs,
    "response_docs": mut_response_docs,
}
ALL = {**MUTATIONS, **DOC_MUTATIONS}


def finalise(ctx, labels):
    out = []
    drops = getattr(ctx, "drop_prefixes", set())
    for l in labels:
        loc = l["location"]
        parts = loc.split(" ")
        opkey = f"{parts[0]} {parts[1]}" if parts[0] in METHODS and len(parts) > 1 else None
        if l["rule"] != "operation-removed":
            if opkey in ctx.removed_ops:
                continue
            if any(loc.startswith(d) for d in drops) and not l.get("_keep"):
                continue
            if opkey and parts[1] in ctx.renamed:
                loc = f"{parts[0]} {ctx.renamed[parts[1]]}" + loc[len(opkey):]
        out.append({k: v for k, v in l.items() if k != "_keep"} | {"location": loc})
    # the same change can be reached twice (e.g. a field docs change inside a shared component); keep one
    seen, uniq = set(), []
    for l in out:
        k = (l["rule"], l["location"])
        if k not in seen:
            seen.add(k)
            uniq.append(l)
    return uniq


# ----------------------------------------------------------------------------- versions and output
def bump(version, scenario):
    if scenario == "nonsemver":
        return "2026-11 release"
    major, minor, patch = (int(x) for x in version.split("."))
    if scenario == "same":
        return version
    if scenario == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if scenario == "minor":
        if major == 0:   # for 0.x a minor bump is a major bump; use patch for the "minor" scenario
            return f"0.{minor}.{patch + 1}"
        return f"{major}.{minor + 1}.0"
    if scenario == "major":
        return f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"
    raise ValueError(scenario)


def is_major(scenario):
    return scenario == "major"


def to_text(spec, fmt, style=0):
    if fmt == "json":
        return json.dumps(spec, indent=2 if style == 0 else 4) + "\n"
    if style == 1:   # YAML written in JSON flow style is still YAML
        return json.dumps(spec, indent=1) + "\n"
    return dump(spec)


def reorder(spec, rng):
    """Same contract, different key/array order (paths, properties, enums, required, parameters)."""
    spec = copy.deepcopy(spec)
    paths = list(spec["paths"].items())
    rng.shuffle(paths)
    spec["paths"] = dict(paths)
    for item in spec["paths"].values():
        for o in item.values():
            if isinstance(o.get("parameters"), list):
                o["parameters"] = list(reversed(o["parameters"]))
            rs = list(o["responses"].items())
            rng.shuffle(rs)
            o["responses"] = dict(rs)
    for s in spec["components"]["schemas"].values():
        props = list(s.get("properties", {}).items())
        rng.shuffle(props)
        if props:
            s["properties"] = dict(props)
        if "required" in s:
            s["required"] = sorted(s["required"])
        for fs in s.get("properties", {}).values():
            if isinstance(fs.get("enum"), list):
                fs["enum"] = list(reversed(fs["enum"]))
    return spec


def make_pair(pid, built, rng, names, scenario, fmt, kind):
    spec = copy.deepcopy(built.spec)
    ctx = Ctx(built, spec, rng)
    labels = []
    applied = []
    for name in names:
        got = None
        for _ in range(6):
            got = ALL[name](ctx)
            if got is not None:
                break
        if got is None:
            return None
        applied.append(name)
        labels += got
    labels = finalise(ctx, labels)
    old_spec = built.spec
    new_spec = spec
    new_spec["info"]["version"] = bump(old_spec["info"]["version"], scenario)
    has_breaking = any(l["severity"] == B for l in labels)
    return {
        "id": pid, "api": built.api["key"], "kind": kind, "mutations": applied, "version_scenario": scenario,
        "format": fmt, "old": to_text(old_spec, fmt), "new": to_text(new_spec, fmt),
        "expected": sorted(labels, key=lambda l: (l["location"], l["rule"])),
        "expected_fail": has_breaking and not is_major(scenario),
    }


def scenario_choice(rng):
    r = rng.random()
    if r < 0.40:
        return "same"
    if r < 0.55:
        return "patch"
    if r < 0.70:
        return "minor"
    if r < 0.97:
        return "major"
    return "nonsemver"


def build_dev():
    rng = random.Random(SEED)
    builts = [Built(a) for a in APIS]
    rows = []
    n = 0

    def add(row):
        nonlocal n
        if row is not None:
            rows.append(row)
            n += 1

    # 1) every mutation on its own, on up to three different APIs
    for name in MUTATIONS:
        apis = list(builts)
        rng.shuffle(apis)
        made = 0
        for b in apis:
            if made == 3:
                break
            fmt = "yaml" if rng.random() < 0.7 else "json"
            row = make_pair(f"dev-{n + 1:03d}", b, rng, [name], scenario_choice(rng), fmt, "single")
            if row is not None and row["expected"]:
                add(row)
                made += 1
    # 2) multi-mutation pairs
    names = list(MUTATIONS)
    for i in range(36):
        b = rng.choice(builts)
        combo = rng.sample(names, rng.choice([2, 2, 3, 3, 4]))
        fmt = "yaml" if rng.random() < 0.7 else "json"
        add(make_pair(f"dev-{n + 1:03d}", b, rng, combo, scenario_choice(rng), fmt, "multi"))
    # 3) docs-only pairs
    dnames = list(DOC_MUTATIONS)
    for i in range(12):
        b = builts[i % len(builts)]
        combo = rng.sample(dnames, rng.choice([1, 2, 3]))
        add(make_pair(f"dev-{n + 1:03d}", b, rng, combo, rng.choice(["same", "patch", "minor"]), "yaml" if i % 3 else "json", "docs-only"))
    # 4) no-op pairs: same contract, reordered and reformatted
    for i in range(10):
        b = builts[i % len(builts)]
        fmt = "yaml" if i % 2 == 0 else "json"
        new = reorder(b.spec, rng)
        new["info"]["version"] = bump(b.spec["info"]["version"], rng.choice(["same", "patch"]))
        add({"id": f"dev-{n + 1:03d}", "api": b.api["key"], "kind": "no-op", "mutations": ["reorder"], "version_scenario": "same-or-patch",
             "format": fmt, "old": to_text(b.spec, fmt), "new": to_text(new, fmt, style=1 if i % 4 == 0 else 0),
             "expected": [], "expected_fail": False})
    # 5) hand-written pairs
    from handwritten_dev import PAIRS
    for hp in PAIRS:
        add({"id": f"dev-{n + 1:03d}", "api": "handwritten", "kind": "handwritten", "mutations": [hp["name"]],
             "version_scenario": hp.get("scenario", "n/a"), "format": hp.get("format", "yaml"),
             "old": hp["old"], "new": hp["new"],
             "expected": sorted(hp["expected"], key=lambda l: (l["location"], l["rule"])), "expected_fail": hp["expected_fail"]})
    return rows


def write_jsonl_gz(rows, path):
    """Write gzip-compressed JSON Lines (the spec texts repeat a lot, so this is ~40x smaller).
    mtime=0 keeps the file byte-identical between runs; tests hash the uncompressed text."""
    import gzip
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    with open(path, "wb") as fh:
        fh.write(gzip.compress(text.encode("utf-8"), compresslevel=9, mtime=0))
    return text


def main():
    rows = build_dev()
    write_jsonl_gz(rows, ROOT / "data" / "dev.jsonl.gz")
    labels = sum(len(r["expected"]) for r in rows)
    print(f"wrote data/dev.jsonl.gz: {len(rows)} pairs, {labels} labelled changes")


if __name__ == "__main__":
    main()
