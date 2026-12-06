"""Held-out base APIs, written AFTER the engine was frozen (see eval/FROZEN.json).

Six new APIs written by hand as YAML text, in styles the dev set does not use: YAML
anchors and aliases, allOf composition, oneOf/anyOf alternatives, OpenAPI 3.1 type lists
and `anyOf: [X, {type: 'null'}]`, components/parameters, /responses, /headers and
/requestBodies, path-level parameters, maps (additionalProperties), arrays of arrays,
integer enums, json + xml responses, multipart and octet-stream bodies, "v"-prefixed versions.
"""

CLINIC = r"""openapi: 3.0.3
info:
  title: CareClinic Appointments API
  version: 2.4.0
  description: Book and manage clinic appointments.
servers:
  - url: https://api.careclinic.example/v2
security:
  - clinicAuth: []
tags:
  - name: patients
  - name: appointments
paths:
  /patients:
    get:
      operationId: listPatients
      summary: Search patients
      parameters:
        - $ref: '#/components/parameters/PageSize'
        - $ref: '#/components/parameters/PageToken'
        - name: name
          in: query
          description: Name prefix
          schema:
            type: string
            minLength: 2
      responses:
        '200':
          description: Matching patients
          content:
            application/json:
              schema:
                type: object
                properties:
                  items:
                    type: array
                    items:
                      $ref: '#/components/schemas/Patient'
                  next_page_token:
                    type: string
    post:
      operationId: registerPatient
      summary: Register a patient
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/PatientInput'
      responses:
        '201':
          description: Registered
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Patient'
        '422':
          $ref: '#/components/responses/Invalid'
  /patients/{patientId}:
    parameters:
      - $ref: '#/components/parameters/PatientId'
    get:
      operationId: getPatient
      summary: Get a patient
      responses:
        '200':
          description: The patient
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Patient'
        '404':
          $ref: '#/components/responses/NotFound'
    put:
      operationId: replacePatient
      summary: Replace patient details
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/PatientInput'
      responses:
        '200':
          description: Updated
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Patient'
        '404':
          $ref: '#/components/responses/NotFound'
  /patients/{patientId}/appointments:
    parameters:
      - $ref: '#/components/parameters/PatientId'
    get:
      operationId: listPatientAppointments
      summary: Appointments of a patient
      parameters:
        - $ref: '#/components/parameters/PageSize'
        - name: from
          in: query
          schema:
            type: string
            format: date
      responses:
        '200':
          description: Appointments
          content:
            application/json:
              schema:
                type: array
                items:
                  $ref: '#/components/schemas/Appointment'
        '404':
          $ref: '#/components/responses/NotFound'
    post:
      operationId: bookAppointment
      summary: Book an appointment
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/AppointmentBase'
      responses:
        '201':
          description: Booked
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Appointment'
        '409':
          description: Slot no longer available
        '422':
          $ref: '#/components/responses/Invalid'
  /appointments/{appointmentId}:
    get:
      operationId: getAppointment
      parameters:
        - name: appointmentId
          in: path
          required: true
          schema:
            type: string
      responses:
        '200':
          description: The appointment
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Appointment'
        '404':
          $ref: '#/components/responses/NotFound'
    delete:
      operationId: cancelAppointment
      parameters:
        - name: appointmentId
          in: path
          required: true
          schema:
            type: string
        - name: reason
          in: query
          schema:
            type: string
            enum: [patient_request, clinic_closed, practitioner_unavailable]
      responses:
        '204':
          description: Cancelled
        '404':
          $ref: '#/components/responses/NotFound'
  /practitioners:
    get:
      operationId: listPractitioners
      summary: Public list of practitioners
      security: []
      parameters:
        - name: specialty
          in: query
          schema:
            type: string
            enum: [general, paediatrics, dermatology, cardiology]
      responses:
        '200':
          description: Practitioners
          content:
            application/json:
              schema:
                type: array
                items:
                  type: object
                  required: [id, name]
                  properties:
                    id:
                      type: string
                    name:
                      type: string
                    specialty:
                      type: string
                      enum: [general, paediatrics, dermatology, cardiology]
components:
  securitySchemes:
    clinicAuth:
      type: http
      scheme: bearer
  parameters:
    PageSize:
      name: page_size
      in: query
      schema:
        type: integer
        minimum: 1
        maximum: 200
        default: 50
    PageToken:
      name: page_token
      in: query
      schema:
        type: string
    PatientId:
      name: patientId
      in: path
      required: true
      schema:
        type: string
        pattern: '^P[0-9]{8}$'
  responses:
    NotFound:
      description: Not found
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/Problem'
    Invalid:
      description: Validation error
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/Problem'
  schemas:
    Problem:
      type: object
      required: [title, status]
      properties:
        title:
          type: string
        status:
          type: integer
        detail:
          type: string
    PatientInput:
      type: object
      required: [given_name, family_name, birth_date]
      properties:
        given_name:
          type: string
          maxLength: 60
        family_name:
          type: string
          maxLength: 60
        birth_date:
          type: string
          format: date
        phone:
          type: string
        insurance_number:
          type: string
          nullable: true
        preferred_language:
          type: string
          enum: [en, ar, ur, tl]
    Patient:
      allOf:
        - $ref: '#/components/schemas/PatientInput'
        - type: object
          required: [id, created_at]
          properties:
            id:
              type: string
            created_at:
              type: string
              format: date-time
    AppointmentBase:
      type: object
      required: [practitioner_id, start, duration_minutes]
      properties:
        practitioner_id:
          type: string
        start:
          type: string
          format: date-time
        duration_minutes:
          type: integer
          enum: [15, 30, 45, 60]
        visit_type:
          type: string
          enum: [in_person, video]
          default: in_person
        notes:
          type: string
          maxLength: 1000
    Appointment:
      allOf:
        - $ref: '#/components/schemas/AppointmentBase'
        - type: object
          required: [id, status]
          properties:
            id:
              type: string
            status:
              type: string
              enum: [booked, checked_in, completed, cancelled, no_show]
"""

AIRLINE = r"""openapi: 3.1.0
info:
  title: SkyRoute Booking API
  version: 5.2.1
servers:
  - url: https://booking.skyroute.example/api
security:
  - agencyKey: []
paths:
  /flights/search:
    post:
      operationId: searchFlights
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [origin, destination, date, passengers]
              properties:
                origin: {$ref: '#/components/schemas/AirportCode'}
                destination: {$ref: '#/components/schemas/AirportCode'}
                date: {type: string, format: date}
                passengers: {type: integer, minimum: 1, maximum: 9}
                cabin: {type: string, enum: [economy, premium, business, first], default: economy}
      responses:
        '200':
          description: Offers
          content:
            application/json:
              schema:
                type: object
                properties:
                  offers:
                    type: array
                    items: {$ref: '#/components/schemas/Offer'}
  /bookings:
    post:
      operationId: createBooking
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/BookingRequest'}
      responses:
        '201':
          description: Booked
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Booking'}
        '402':
          description: Payment declined
  /bookings/{pnr}:
    get:
      operationId: getBooking
      parameters:
        - {name: pnr, in: path, required: true, schema: {type: string, pattern: '^[A-Z0-9]{6}$'}}
      responses:
        '200':
          description: Booking
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Booking'}
        '404': {description: Unknown PNR}
    delete:
      operationId: cancelBooking
      parameters:
        - {name: pnr, in: path, required: true, schema: {type: string, pattern: '^[A-Z0-9]{6}$'}}
      responses:
        '200':
          description: Cancellation receipt
          content:
            application/json:
              schema:
                type: object
                properties:
                  refund: {$ref: '#/components/schemas/Money'}
                  cancelled_at: {type: string, format: date-time}
  /bookings/{pnr}/seats:
    put:
      operationId: chooseSeats
      parameters:
        - {name: pnr, in: path, required: true, schema: {type: string, pattern: '^[A-Z0-9]{6}$'}}
      requestBody:
        content:
          application/json:
            schema:
              type: array
              items:
                type: object
                required: [passenger_index, segment_index, seat]
                properties:
                  passenger_index: {type: integer, minimum: 0}
                  segment_index: {type: integer, minimum: 0}
                  seat: {type: string, pattern: '^[0-9]{1,2}[A-K]$'}
      responses:
        '204': {description: Seats saved}
components:
  securitySchemes:
    agencyKey: {type: apiKey, in: header, name: X-Agency-Key}
  schemas:
    AirportCode: {type: string, pattern: '^[A-Z]{3}$'}
    Money:
      type: object
      required: [amount, currency]
      properties:
        amount: {type: string}
        currency: {type: string, enum: [AED, SAR, USD, EUR]}
    Endpoint:
      type: object
      required: [airport, at]
      properties:
        airport: {$ref: '#/components/schemas/AirportCode'}
        terminal: {type: ['string', 'null']}
        at: {type: string, format: date-time}
    Segment:
      type: object
      required: [flight_number, departure, arrival]
      properties:
        flight_number: {type: string, maxLength: 7}
        departure: {$ref: '#/components/schemas/Endpoint'}
        arrival: {$ref: '#/components/schemas/Endpoint'}
        aircraft: {type: string}
    Offer:
      type: object
      required: [offer_id, price, itinerary]
      properties:
        offer_id: {type: string}
        price: {$ref: '#/components/schemas/Money'}
        itinerary:
          type: object
          properties:
            segments:
              type: array
              items: {$ref: '#/components/schemas/Segment'}
            stops: {type: integer, minimum: 0}
    Passenger:
      type: object
      required: [given_name, family_name, type]
      properties:
        given_name: {type: string}
        family_name: {type: string}
        type: {type: string, enum: [adult, child, infant]}
        passport:
          type: object
          properties:
            number: {type: string, maxLength: 20}
            expiry: {type: string, format: date}
            nationality: {type: string, pattern: '^[A-Z]{2}$'}
    CardPayment:
      type: object
      required: [kind, token]
      properties:
        kind: {type: string, enum: [card]}
        token: {type: string}
    WalletPayment:
      type: object
      required: [kind, wallet]
      properties:
        kind: {type: string, enum: [wallet]}
        wallet: {type: string, enum: [apple_pay, google_pay]}
    BookingRequest:
      type: object
      required: [offer_id, passengers, payment]
      properties:
        offer_id: {type: string}
        passengers:
          type: array
          minItems: 1
          items: {$ref: '#/components/schemas/Passenger'}
        payment:
          oneOf:
            - $ref: '#/components/schemas/CardPayment'
            - $ref: '#/components/schemas/WalletPayment'
        contact_email: {type: string, format: email}
    Booking:
      type: object
      required: [pnr, status, passengers, segments, total]
      properties:
        pnr: {type: string}
        status: {type: string, enum: [confirmed, ticketed, cancelled]}
        passengers:
          type: array
          items: {$ref: '#/components/schemas/Passenger'}
        segments:
          type: array
          items: {$ref: '#/components/schemas/Segment'}
        total: {$ref: '#/components/schemas/Money'}
        payment:
          oneOf:
            - $ref: '#/components/schemas/CardPayment'
            - $ref: '#/components/schemas/WalletPayment'
"""

LMS = r"""openapi: 3.0.3
info:
  title: Campus LMS API
  version: 0.8.3
  description: Courses, enrolments and assignments.
servers:
  - url: https://lms.campus.example/api/v0
x-shared:
  page-params: &pageParams
    - name: offset
      in: query
      schema: {type: integer, minimum: 0, default: 0}
    - name: limit
      in: query
      schema: {type: integer, minimum: 1, maximum: 100, default: 25}
  read-scope: &readScope
    - campus_oauth: [lms.read]
  write-scope: &writeScope
    - campus_oauth: [lms.write]
  course-id: &courseId
    name: courseId
    in: path
    required: true
    schema: {type: string, format: uuid}
  grade: &grade
    type: object
    required: [score, max_score]
    properties:
      score: {type: number, minimum: 0}
      max_score: {type: number, minimum: 1}
      letter: {type: string, enum: [A, B, C, D, F]}
paths:
  /courses:
    get:
      operationId: listCourses
      security: *readScope
      parameters: *pageParams
      responses:
        '200':
          description: Courses
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Course'}
    post:
      operationId: createCourse
      security: *writeScope
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/Course'}
      responses:
        '201':
          description: Created
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Course'}
  /courses/{courseId}/enrolments:
    get:
      operationId: listEnrolments
      security: *readScope
      parameters:
        - *courseId
        - name: status
          in: query
          schema: {type: string, enum: [active, withdrawn, completed]}
      responses:
        '200':
          description: Enrolments
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Enrolment'}
    post:
      operationId: enrolStudent
      security: *writeScope
      parameters:
        - *courseId
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [student_id]
              properties:
                student_id: {type: string}
                audit: {type: boolean, default: false}
      responses:
        '201':
          description: Enrolled
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Enrolment'}
  /courses/{courseId}/assignments/{assignmentId}/submissions:
    get:
      operationId: listSubmissions
      security: *readScope
      parameters:
        - *courseId
        - {name: assignmentId, in: path, required: true, schema: {type: integer}}
      responses:
        '200':
          description: Submissions
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Submission'}
    post:
      operationId: submitAssignment
      security: *writeScope
      parameters:
        - *courseId
        - {name: assignmentId, in: path, required: true, schema: {type: integer}}
      requestBody:
        required: true
        content:
          multipart/form-data:
            schema:
              type: object
              required: [file]
              properties:
                file: {type: string, format: binary}
                comment: {type: string, maxLength: 2000}
      responses:
        '201':
          description: Submitted
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Submission'}
components:
  securitySchemes:
    campus_oauth:
      type: oauth2
      flows:
        authorizationCode:
          authorizationUrl: https://auth.campus.example/authorize
          tokenUrl: https://auth.campus.example/token
          scopes:
            lms.read: Read courses
            lms.write: Change courses
            lms.grade: Grade work
  schemas:
    Course:
      type: object
      required: [id, code, title]
      properties:
        id: {type: string, format: uuid, readOnly: true}
        code: {type: string, pattern: '^[A-Z]{3}[0-9]{3}$'}
        title: {type: string, maxLength: 120}
        credits: {type: integer, minimum: 1, maximum: 12}
        term: {type: string, enum: [fall, spring, summer]}
    Enrolment:
      type: object
      required: [student_id, status]
      properties:
        student_id: {type: string}
        status: {type: string, enum: [active, withdrawn, completed]}
        final_grade: *grade
    Submission:
      type: object
      required: [id, submitted_at]
      properties:
        id: {type: integer}
        submitted_at: {type: string, format: date-time}
        late: {type: boolean}
        grade: *grade
"""

IOT = r"""openapi: 3.1.0
info:
  title: GridSense Telemetry API
  version: 1.9.0
servers:
  - url: https://telemetry.gridsense.example
security:
  - deviceToken: []
paths:
  /devices:
    get:
      operationId: listDevices
      parameters:
        - name: X-Api-Version
          in: header
          schema: {type: string, enum: ['2025-01', '2026-01']}
        - name: site
          in: query
          schema: {type: string}
      responses:
        '200':
          description: Devices
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Device'}
  /devices/{deviceId}:
    patch:
      operationId: updateDevice
      parameters:
        - {name: deviceId, in: path, required: true, schema: {type: string}}
      requestBody:
        content:
          application/merge-patch+json:
            schema:
              type: object
              properties:
                labels: {$ref: '#/components/schemas/Labels'}
                sampling_interval_s: {type: integer, enum: [10, 30, 60, 300]}
                geofence: {$ref: '#/components/schemas/Polygon'}
      responses:
        '200':
          description: Updated device
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Device'}
  /devices/{deviceId}/readings:
    post:
      operationId: ingestReadings
      parameters:
        - {name: deviceId, in: path, required: true, schema: {type: string}}
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [readings]
              properties:
                readings:
                  type: array
                  maxItems: 500
                  items: {$ref: '#/components/schemas/Reading'}
      responses:
        '202':
          description: Accepted for processing
          headers:
            X-Batch-Id: {schema: {type: string}}
    get:
      operationId: queryReadings
      parameters:
        - {name: deviceId, in: path, required: true, schema: {type: string}}
        - {name: metric, in: query, required: true, schema: {type: string, enum: [voltage, current, temperature, humidity]}}
        - {name: since, in: query, schema: {type: string, format: date-time}}
      responses:
        '200':
          description: Readings
          content:
            application/json:
              schema:
                type: object
                properties:
                  unit: {type: string}
                  series:
                    type: array
                    items:
                      type: array
                      minItems: 2
                      maxItems: 2
                      items: {type: number}
components:
  securitySchemes:
    deviceToken: {type: http, scheme: bearer, bearerFormat: opaque}
  schemas:
    Labels:
      type: object
      additionalProperties: {type: string, maxLength: 64}
    Polygon:
      type: array
      items:
        type: array
        minItems: 2
        maxItems: 2
        items: {type: number}
    Reading:
      type: object
      required: [metric, value, at]
      properties:
        metric: {type: string, enum: [voltage, current, temperature, humidity]}
        value: {type: number}
        at: {type: string, format: date-time}
        quality: {type: integer, enum: [0, 1, 2]}
    Device:
      type: object
      required: [id, model, status]
      properties:
        id: {type: string}
        model: {type: string}
        status: {type: string, enum: [online, offline, maintenance]}
        firmware: {type: string, pattern: '^[0-9]+\.[0-9]+\.[0-9]+$'}
        labels: {$ref: '#/components/schemas/Labels'}
        location:
          type: object
          properties:
            site: {type: string}
            coordinates: {type: array, items: {type: number}, minItems: 2, maxItems: 2}
        geofence: {$ref: '#/components/schemas/Polygon'}
        last_seen: {type: ['string', 'null'], format: date-time}
"""

REALESTATE = r"""openapi: 3.0.3
info:
  title: HomeFinder Listings API
  version: 3.0.4
servers:
  - url: https://api.homefinder.example/v3
security:
  - partnerKey: []
  - partnerOAuth: [listings]
paths:
  /listings:
    get:
      operationId: searchListings
      parameters:
        - {name: city, in: query, required: true, schema: {type: string}}
        - {name: min_price, in: query, schema: {type: integer, minimum: 0}}
        - {name: max_price, in: query, schema: {type: integer, minimum: 0}}
        - {name: bedrooms, in: query, schema: {type: integer, enum: [0, 1, 2, 3, 4, 5]}}
        - {name: furnished, in: query, schema: {type: boolean}}
      responses:
        '200':
          description: Listings
          headers:
            X-RateLimit-Remaining: {$ref: '#/components/headers/RateLimit'}
          content:
            application/json:
              schema:
                type: object
                properties:
                  results: {type: array, items: {$ref: '#/components/schemas/Listing'}}
                  total: {type: integer}
            application/xml:
              schema:
                type: object
                properties:
                  results: {type: array, items: {$ref: '#/components/schemas/Listing'}}
                  total: {type: integer}
    post:
      operationId: createListing
      requestBody: {$ref: '#/components/requestBodies/ListingBody'}
      responses:
        '201':
          description: Created
          headers:
            Location: {schema: {type: string, format: uri}}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Listing'}
  /listings/{listingId}:
    get:
      operationId: getListing
      parameters:
        - {name: listingId, in: path, required: true, schema: {type: integer}}
      responses:
        '200':
          description: Listing
          headers:
            X-RateLimit-Remaining: {$ref: '#/components/headers/RateLimit'}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Listing'}
    put:
      operationId: updateListing
      parameters:
        - {name: listingId, in: path, required: true, schema: {type: integer}}
      requestBody: {$ref: '#/components/requestBodies/ListingBody'}
      responses:
        '200':
          description: Updated
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Listing'}
  /listings/{listingId}/viewings:
    post:
      operationId: requestViewing
      parameters:
        - {name: listingId, in: path, required: true, schema: {type: integer}}
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [name, phone, slot]
              properties:
                name: {type: string}
                phone: {type: string}
                slot: {type: string, format: date-time}
                message: {type: string, maxLength: 500}
      responses:
        '202': {description: Request received}
  /agents/{agentId}:
    get:
      operationId: getAgent
      security: []
      parameters:
        - {name: agentId, in: path, required: true, schema: {type: string}}
      responses:
        '200':
          description: Agent profile
          content:
            application/json:
              schema:
                type: object
                properties:
                  name: {type: string}
                  agency: {type: string}
                  licence_no: {type: string}
                  languages: {type: array, items: {type: string}}
components:
  securitySchemes:
    partnerKey: {type: apiKey, in: header, name: X-Partner-Key}
    partnerOAuth:
      type: oauth2
      flows:
        clientCredentials:
          tokenUrl: https://auth.homefinder.example/token
          scopes: {listings: Manage listings}
  headers:
    RateLimit:
      description: Calls left in this window
      schema: {type: integer}
  requestBodies:
    ListingBody:
      required: true
      content:
        application/json:
          schema: {$ref: '#/components/schemas/ListingInput'}
  schemas:
    Address:
      type: object
      required: [city, area]
      properties:
        building: {type: string}
        area: {type: string}
        city: {type: string, enum: [Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah]}
        geo:
          type: object
          properties:
            lat: {type: number}
            lng: {type: number}
    ListingInput:
      type: object
      required: [title, price, address, type]
      properties:
        title: {type: string, maxLength: 100}
        price: {type: integer, minimum: 1}
        currency: {type: string, enum: [AED], default: AED}
        type: {type: string, enum: [apartment, villa, townhouse, office]}
        bedrooms: {type: integer, minimum: 0, maximum: 10}
        address: {$ref: '#/components/schemas/Address'}
        amenities: {type: array, items: {type: string}, uniqueItems: true}
    Listing:
      allOf:
        - $ref: '#/components/schemas/ListingInput'
        - type: object
          required: [id, status]
          properties:
            id: {type: integer}
            status: {type: string, enum: [active, under_offer, sold, withdrawn]}
            published_at: {type: string, format: date-time, nullable: true}
"""

CLAIMS = r"""openapi: 3.1.0
info:
  title: ShieldCover Claims API
  version: v4.1.0
servers:
  - url: https://claims.shieldcover.example/v4
security:
  - claimsAuth: ['claims:write']
paths:
  /claims:
    post:
      operationId: fileClaim
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/ClaimSubmission'}
      responses:
        '201':
          description: Claim filed
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Claim'}
        '422': {description: Invalid claim}
  /claims/{claimId}:
    get:
      operationId: getClaim
      security:
        - claimsAuth: ['claims:read']
      parameters:
        - {name: claimId, in: path, required: true, schema: {type: string}}
      responses:
        '200':
          description: Claim
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Claim'}
  /claims/{claimId}/documents:
    post:
      operationId: uploadDocument
      parameters:
        - {name: claimId, in: path, required: true, schema: {type: string}}
        - {name: kind, in: query, required: true, schema: {type: string, enum: [photo, police_report, invoice, medical_report]}}
      requestBody:
        required: true
        content:
          application/octet-stream:
            schema: {type: string, format: binary}
      responses:
        '201':
          description: Stored
          content:
            application/json:
              schema:
                type: object
                properties:
                  document_id: {type: string}
                  size_bytes: {type: integer, maximum: 10485760}
  /policies/{policyNo}:
    get:
      operationId: getPolicy
      security:
        - claimsAuth: ['claims:read']
      parameters:
        - {name: policyNo, in: path, required: true, schema: {type: string, pattern: '^SC-[0-9]{9}$'}}
      responses:
        '200':
          description: Policy
          content:
            application/json:
              schema:
                type: object
                required: [policy_no, holder, cover]
                properties:
                  policy_no: {type: string}
                  holder:
                    type: object
                    properties:
                      name: {type: string}
                      id_last4: {type: string, pattern: '^[0-9]{4}$'}
                  cover:
                    type: object
                    properties:
                      type: {type: string, enum: [motor, home, travel]}
                      limits:
                        type: object
                        properties:
                          per_claim: {$ref: '#/components/schemas/Amount'}
                          annual: {$ref: '#/components/schemas/Amount'}
                          excess: {$ref: '#/components/schemas/Amount'}
components:
  securitySchemes:
    claimsAuth:
      type: oauth2
      flows:
        clientCredentials:
          tokenUrl: https://login.shieldcover.example/oauth2/token
          scopes:
            'claims:read': Read claims
            'claims:write': File claims
  schemas:
    Amount:
      type: object
      required: [value, currency]
      properties:
        value: {type: number, minimum: 0}
        currency: {type: string, enum: [AED, OMR, QAR]}
    VehicleIncident:
      type: object
      title: VehicleIncident
      required: [kind, plate, damage]
      properties:
        kind: {type: string, enum: [vehicle]}
        plate: {type: string, maxLength: 10}
        damage: {type: string, enum: [minor, major, total_loss]}
        third_party:
          anyOf:
            - $ref: '#/components/schemas/ThirdParty'
            - type: 'null'
    PropertyIncident:
      type: object
      title: PropertyIncident
      required: [kind, cause]
      properties:
        kind: {type: string, enum: [property]}
        cause: {type: string, enum: [fire, flood, theft, other]}
        rooms_affected: {type: integer, minimum: 1}
    ThirdParty:
      type: object
      properties:
        name: {type: string}
        insurer: {type: string}
        plate: {type: string}
    ClaimBase:
      type: object
      required: [policy_no, occurred_at, incident]
      properties:
        policy_no: {type: string, pattern: '^SC-[0-9]{9}$'}
        occurred_at: {type: string, format: date-time}
        description: {type: string, maxLength: 4000}
        estimated_loss: {$ref: '#/components/schemas/Amount'}
        incident:
          oneOf:
            - $ref: '#/components/schemas/VehicleIncident'
            - $ref: '#/components/schemas/PropertyIncident'
    ClaimSubmission:
      allOf:
        - $ref: '#/components/schemas/ClaimBase'
        - type: object
          properties:
            contact_phone: {type: string}
    Claim:
      allOf:
        - $ref: '#/components/schemas/ClaimBase'
        - type: object
          required: [id, status]
          properties:
            id: {type: string}
            status: {type: string, enum: [submitted, assessing, approved, rejected, paid]}
            payout: {$ref: '#/components/schemas/Amount'}
"""

APIS = {"clinic": CLINIC, "airline": AIRLINE, "lms": LMS, "iot": IOT, "realestate": REALESTATE, "claims": CLAIMS}
