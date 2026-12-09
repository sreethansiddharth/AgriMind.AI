# AgriMind AI --- Product Requirements & Build Specification

**Document type:** Product Requirements Document (PRD) and
implementation requirements\
**Product:** AgriMind AI (working name)\
**Initial market:** India, with a launch path that can begin in one
state/district and expand nationally\
**Platforms:** Responsive web application first, followed by Android and
iOS mobile applications\
**Business model:** Freemium B2C + B2B subscriptions + transaction
commissions + optional hardware/services\
**Status:** Requirements baseline --- implementation has not yet begun

------------------------------------------------------------------------

## 1. Product vision

Build a unified agriculture intelligence and farm-management platform
that helps farmers make better decisions and helps agricultural
organisations manage farms, crops, livestock, resources and business
operations.

The product must not feel like a collection of unrelated AI tools. It
must maintain a shared farm profile and connect information across
modules. For example, a crop-health scan may use the registered crop,
field location, crop age, recent weather, soil information and
irrigation history to produce a more relevant preliminary assessment.

The platform must be commercially deployable, secure, maintainable,
accessible to users with varying levels of digital literacy, and capable
of expanding from a web application into mobile applications without
rebuilding the backend.

### Product outcomes

1.  Help farmers identify crop and livestock issues earlier.
2.  Improve irrigation, soil and input-use decisions.
3.  Make useful market and weather information easier to understand.
4.  Help farms record operations, inventory, expenses and revenue.
5.  Help FPOs and agricultural businesses monitor multiple farms.
6.  Connect uncertain or high-risk cases to verified human experts.
7.  Generate measurable customer value that supports recurring revenue.

### Product principles

-   **Trust before automation:** show uncertainty; never invent
    diagnoses, prices, contacts or recommendations.
-   **Human escalation:** high-risk or uncertain cases must have a route
    to qualified human support.
-   **Explainability:** show why a recommendation was made, its inputs,
    limitations and timestamp.
-   **Low-bandwidth usability:** support slow connections, compressed
    images and resumable uploads where practical.
-   **Localisation:** design for Indian crops, regions, languages,
    units, seasons and agricultural workflows.
-   **Privacy by design:** collect only necessary data and obtain
    explicit permissions.
-   **Commercial viability:** measure customer outcomes such as reduced
    water use, lower waste, improved response time or better operational
    visibility.
-   **Modular delivery:** architect for all modules, but release and
    validate them in stages.

------------------------------------------------------------------------

## 2. Target users and roles

The system must support multiple user types with role-based access
control.

### 2.1 Individual farmer

Can: - Register and manage a personal account. - Create one or more
farms and fields. - Add crops, planting dates, acreage and farming
methods. - Use permitted AI features. - Upload crop photographs and
create disease cases. - View irrigation, weather, soil and market
information. - Record farm activities, expenses, income and inventory. -
Manage livestock records where enabled. - Purchase or upgrade a
subscription. - Contact support and request expert assistance. - Control
profile, consent, data export and account deletion.

### 2.2 Farm owner / farm manager

Can: - Manage one or more farms and fields. - Invite workers and assign
roles. - Record tasks, inputs, inventory and production. - Review
farm-level dashboards and reports. - Manage organisation billing where
authorised. - View audit history for relevant operations.

### 2.3 Farm worker

Can, according to assigned permissions: - View assigned tasks. - Record
completion and field observations. - Upload photographs. - Record input
usage and activity. - Cannot view private financial information or
manage billing unless explicitly authorised.

### 2.4 FPO / cooperative administrator

Can: - Manage an organisation and its members. - Add or invite farmers
with consent. - View only farms and data assigned to the organisation. -
Monitor aggregate crop, production and issue trends. - Create reports
and manage organisation subscription. - Assign agricultural experts or
field officers.

### 2.5 Agricultural expert / agronomist

Can: - Access cases explicitly assigned to them or shared with their
organisation. - Review photographs, symptoms, location (if shared), crop
details and AI assessment. - Request additional information. - Record an
expert assessment and recommended next steps. - Mark a case as resolved,
referred or requiring laboratory confirmation. - Maintain professional
profile, qualifications and service area. - Must not access unrelated
farmer records.

### 2.6 Organisation administrator

Can: - Manage organisation users, roles, permissions, subscriptions and
billing. - Configure organisation-level settings. - View permitted
organisation analytics. - Access audit logs. - Cannot bypass
platform-level security or access data outside their organisation.

### 2.7 Platform administrator

Can: - Manage users, organisations, plans, feature entitlements and
support cases. - Verify expert and service-centre directory records. -
Review abuse, fraud and security alerts. - Manage approved knowledge
sources and model versions. - View platform audit and operational
metrics. - Use privileged actions only with strong authentication and
audit logging.

### 2.8 Support agent

Can: - View support tickets and the minimum customer information
needed. - Help with account, payment and application issues. - Cannot
access sensitive farm data or expert case attachments unless
specifically authorised.

------------------------------------------------------------------------

## 3. Authentication, authorisation and account security

**Authentication is a critical, first-class product requirement. It must
be implemented before exposing farm data or paid features.**

### 3.1 Registration methods

Support: - Email and password registration. - Email verification before
enabling sensitive account actions. - Phone number registration with OTP
where an approved SMS provider is configured. - Optional Google sign-in
using OAuth 2.0 / OpenID Connect. - Future support for additional
identity providers without redesigning user records.

Do not assume that a phone number or email address is verified merely
because it was entered.

### 3.2 Login

Provide: - Email/phone plus password login, according to the verified
account method. - OTP login only if enabled and rate-limited. - Google
sign-in where configured. - Clear error messages that do not reveal
whether an account exists. - Login throttling and abuse detection. -
Secure session management. - Logout from current device and logout from
all devices.

### 3.3 Password requirements

-   Store passwords only as strong salted password hashes using Argon2id
    or an equivalently approved password-hashing algorithm.
-   Never store or log plaintext passwords.
-   Enforce reasonable minimum length and reject commonly compromised
    passwords.
-   Support password change after re-authentication.
-   Provide secure password reset using short-lived, single-use tokens.
-   Rate-limit reset requests and avoid account enumeration.
-   Invalidate appropriate sessions after password reset or credential
    compromise.

### 3.4 Email and phone verification

-   Use time-limited, single-use verification tokens or OTPs.
-   Rate-limit sending and verification attempts.
-   Expire old codes when a new code is issued.
-   Do not reveal verification codes in application logs.
-   Provide a resend flow with cooldown and abuse controls.

### 3.5 Multi-factor authentication

Provide optional MFA for ordinary users and require stronger
authentication for privileged roles: - TOTP authenticator app support
for administrators and organisation administrators. - Recovery codes
stored securely in hashed form. - Step-up authentication for sensitive
actions such as changing payout details, exporting large datasets,
changing ownership or disabling security controls. - Consider
passkeys/WebAuthn as a future enhancement.

### 3.6 Sessions and tokens

Recommended approach: - Use short-lived access tokens and rotating
refresh tokens, or secure server-managed sessions. - For browser
sessions, prefer Secure, HttpOnly, SameSite cookies and appropriate CSRF
protection. - Do not store long-lived access or refresh tokens in
browser localStorage. - Rotate refresh tokens and detect reuse. - Revoke
sessions on logout, password reset, account suspension and suspicious
activity. - Keep secrets and signing keys in a managed secret store. -
Define access-token lifetime, refresh-token lifetime and revocation
behaviour in implementation documentation.

### 3.7 Role-based access control (RBAC)

Enforce permissions on the backend, not only by hiding frontend buttons.

Example permissions: - `farm.read` - `farm.create` - `farm.update` -
`farm.delete` - `field.manage` - `crop.manage` - `case.create` -
`case.read_own` - `case.read_assigned` - `case.assign` -
`case.expert_review` - `finance.read` - `finance.manage` -
`inventory.manage` - `organisation.manage_members` -
`subscription.manage` - `platform.user_admin` -
`platform.directory_admin`

Every request involving a farm, case, organisation, file or financial
record must verify ownership or explicit access. Prevent insecure direct
object references (IDOR).

### 3.8 Account lifecycle

Implement: - Registration and verification. - Login and logout. -
Forgot/reset password. - Change email/phone with re-verification. -
Change password. - View active sessions and revoke sessions. - Account
suspension and reactivation. - Data export request. - Account deletion
request and documented retention exceptions. - Consent management. -
Support-assisted recovery with identity checks.

### 3.9 Authentication acceptance criteria

-   Unverified users cannot perform actions requiring a verified
    identity.
-   A user cannot access another user's farm, images, cases, invoices or
    reports by changing an ID.
-   A farm worker cannot access finance features without permission.
-   Expired, revoked or reused refresh tokens are rejected.
-   Password reset tokens are single-use and expire.
-   Sensitive admin actions require MFA or step-up authentication.
-   Authentication and authorisation events are auditable.
-   Automated tests cover role boundaries and cross-tenant isolation.

------------------------------------------------------------------------

## 4. Organisation, farm and field management

### 4.1 Farmer profile

Store only necessary information: - Display name. - Verified email
and/or phone. - Preferred language. - Country, state, district and
locality. - Preferred units. - Notification preferences. - Consent and
privacy settings.

Do not require precise GPS location for ordinary account creation.

### 4.2 Farm profile

A user may own, manage or have access to multiple farms.

Farm fields: - Farm name. - Approximate address or village. - Optional
geolocation, collected with permission. - Total area and unit. -
Ownership/management relationship. - Irrigation type. - Soil type, if
known. - Farm photos/documents, optional. - Time zone and preferred
language.

### 4.3 Field / plot management

Each farm can contain multiple plots.

Fields: - Plot name or identifier. - Boundary polygon or approximate
location. - Area. - Crop and variety. - Sowing/transplanting date. -
Crop stage. - Irrigation method. - Soil information. - Historical crop
cycles. - Notes and attachments.

Use PostGIS for geospatial data. Support manual field entry when GPS or
mapping is unavailable.

### 4.4 Farm timeline

Maintain a chronological history of: - Crop planting. - Irrigation. -
Fertiliser and input application. - Disease scans. - Expert
recommendations. - Harvests. - Expenses and sales. - Weather alerts. -
Livestock events. - Task completion.

The timeline should power the farm assistant and analytics, subject to
user permissions.

------------------------------------------------------------------------

## 5. Functional modules

## 5.1 Crop Health and Plant Doctor

### Purpose

Help users inspect crop symptoms, receive a preliminary AI assessment
and obtain qualified help when the model is uncertain or the issue is
serious.

### Features

-   Capture a photo from camera or upload an image.
-   Support multiple images per case.
-   Select crop, variety, plant age and affected plant part.
-   Capture symptom description and onset.
-   Optional GPS/location permission.
-   Image quality checks: blur, lighting, distance, obstruction and
    wrong subject.
-   Detect whether an image contains a plant/leaf.
-   Crop and affected-region detection/segmentation where supported.
-   Classify known diseases, pests and visible disorders within
    validated model coverage.
-   Identify possible nutrient or environmental stress, clearly labelled
    as possibilities.
-   Estimate visible severity only where validated.
-   Return confidence/uncertainty and alternative possibilities.
-   Show evidence such as observed visual features.
-   Provide safe, regionally appropriate next steps from approved
    agricultural sources.
-   Save scan history and compare follow-up images.
-   Allow user feedback and expert correction.
-   Escalate uncertain or high-risk cases.

### Required output

-   Case ID.
-   Crop identification and confidence.
-   Possible issue(s), not an unsupported definitive diagnosis.
-   Model confidence and uncertainty status.
-   Visible symptoms identified.
-   Severity estimate, if validated.
-   Missing information / recommended additional photos.
-   Safe next steps.
-   Source and date of any agricultural guidance.
-   Expert escalation status.

### Unknown / unfamiliar disease workflow

The product must never claim that a disease is new to the planet based
solely on an image.

When the model cannot confidently match a case: 1. Mark it as
`unclassified` or `needs_review`. 2. Explain that the system cannot
reliably identify it. 3. Check image quality and request more photos or
details. 4. Retrieve similar known cases with clear uncertainty labels.
5. Check for nearby reports only when location sharing is permitted. 6.
Create a case for expert review. 7. Find relevant, verified agricultural
support centres. 8. Provide verified contact information, address,
directions and opening information where available. 9. Let the farmer
call, navigate or submit the case. 10. Track expert feedback and
follow-up.

### Safety rules

-   Never prescribe a pesticide, dosage or chemical mixture solely from
    an uncertain image classification.
-   Treatment content must be sourced from current, regionally
    applicable, approved guidance and include label-following warnings.
-   Escalate suspected severe, rapidly spreading or unusual outbreaks.
-   Clearly distinguish AI suggestions from expert-confirmed diagnoses.
-   Include a way to report a wrong or harmful recommendation.

## 5.2 Agricultural Expert and Help Centre Directory

### Features

-   Search by current location (only with permission), district, crop
    and expertise.
-   Search Krishi Vigyan Kendras (KVKs), State Agriculture Departments,
    agricultural universities, ICAR institutes, plant clinics and
    extension officers.
-   Filter by crop, plant pathology, horticulture, soil science or
    livestock expertise.
-   Show verified name, organisation, address, phone, email, service
    area and available hours.
-   Show distance and directions when reliable geospatial data is
    available.
-   Display source and last-verified date for every directory record.
-   Report incorrect contact details.
-   Allow experts to accept, reject, assign or refer a case.
-   Support case attachments and secure messaging where enabled.

### Directory integrity

-   Seed records only from official or otherwise trusted sources.
-   Do not fabricate helpline numbers, locations or opening hours.
-   Mark unavailable or unverified details clearly.
-   Create an admin workflow to verify records periodically.
-   Maintain provenance and update history.

## 5.3 AI Irrigation Advisor

Features: - Register crop, field, growth stage, soil and irrigation
method. - Integrate weather forecast and rainfall observations. - Use
soil-moisture sensor data where available. - Estimate crop water
requirements using validated agronomic methods. - Recommend whether
irrigation is needed and explain why. - Estimate amount/duration only
when required inputs and calibration are available. - Support water-use
history and field-level comparisons. - Alert users about likely
rainfall, heat stress or irrigation risks. - Show uncertainty and
missing inputs. - Allow farmer feedback on actual irrigation and
outcomes.

Do not provide false precision when soil, crop stage, weather or sensor
data is missing.

## 5.4 AI Farm Price and Market Advisor

Features: - Show available market/mandi prices by commodity and
location. - Show market, date, unit, min/modal/max price where source
provides them. - Compare nearby markets. - Show historical trends. -
Forecast prices only when adequate historical data and evaluation
support it. - Explain forecast uncertainty and horizon. - Allow
watchlists and price alerts. - Provide harvest and selling-planning
insights. - Show data source and last-updated timestamp.

Do not describe a forecast as a guaranteed future price or personalised
financial advice.

## 5.5 Livestock Intelligence

Features: - Register animals or groups, species, breed, age and
identification. - Track feeding, milk production, weight and health
events. - Record vaccination and veterinary visits. - Upload images and
observations. - Optional integration with cameras, microphones and IoT
sensors. - Detect validated changes in movement, feeding or sound
patterns. - Generate alerts for unusual behaviour or reduced activity. -
Provide reminders and herd-level reports. - Escalate suspected health
issues to a veterinarian.

The system must not claim a veterinary diagnosis from audio/video alone.

## 5.6 Weather and Farm Alerts

Features: - Location-specific weather forecasts. - Rainfall,
temperature, humidity, wind and other available variables. - Severe
weather notifications where reliable official alerts are available. -
Crop-specific weather context. - Irrigation and field-operation
alerts. - User-configurable notifications. - Source, issue time and
validity period. - Alert history and acknowledgement.

Use licensed/authorised APIs and official sources where possible.
Clearly distinguish forecasts from observed conditions.

## 5.7 Soil and Nutrient Intelligence

Features: - Store soil-test results and uploaded reports. - Support
manual values and lab integrations. - Track pH, organic carbon, NPK and
other available parameters. - Explain soil-test results in accessible
language. - Relate soil data to registered crops. - Provide
source-backed, regionally relevant guidance. - Track changes across
tests. - Refer users to soil-testing laboratories where appropriate.

Do not infer exact nutrient levels from a photograph. Image-based
observations must be labelled as non-diagnostic.

## 5.8 Yield Prediction

Features: - Record crop, variety, planting date, field area and crop
stage. - Use historical yield, weather, soil and management data where
available. - Produce field-level estimates and ranges. - Show factors
affecting the estimate. - Compare estimates with actual harvest. - Track
model error by crop, region and forecast horizon. - Provide
organisation-level aggregate forecasts with appropriate permissions.

Do not provide a single precise yield figure without uncertainty.

## 5.9 Farm Operations Management

Features: - Task creation and assignment. - Planting, irrigation,
spraying, fertilising and harvesting schedules. - Labour and activity
records. - Equipment register and maintenance reminders. - Input usage
logs. - Task status, due dates and notifications. - Photo evidence and
notes. - Farm/field calendars. - Multi-farm dashboards for authorised
organisations.

## 5.10 Inventory and Input Management

Features: - Record seeds, fertilisers, crop-protection products, feed,
tools and spare parts. - Quantity, unit, purchase date, supplier, cost
and batch/expiry information. - Stock in/out and usage by field. -
Low-stock alerts. - Expiry alerts. - Purchase history. - Supplier
directory. - Role-based approval for purchases. - Inventory valuation
and reports.

Any crop-protection product information must follow applicable Indian
laws and approved labels.

## 5.11 Marketplace

Features: - Product and produce listings. - Seller and buyer accounts. -
Search, categories and location filters. - Product details, quantities,
units, price and availability. - Enquiry and order workflows. - Seller
verification and moderation. - Reviews and dispute handling. -
Commission configuration. - Order status and notifications. - Payment
integration through a compliant payment provider. - Refund, cancellation
and invoice workflows. - Clear seller terms and platform fees.

Do not hold customer funds or operate an escrow arrangement without
appropriate legal and payment-provider review. Validate marketplace,
e-commerce, tax and consumer-protection obligations before launch.

## 5.12 Farm Finance and Profit Analytics

Features: - Record expenses, income and sales. - Categorise labour,
seeds, fertiliser, equipment, irrigation, transport and other costs. -
Link expenses to farm, plot and crop cycle. - Track invoices and
receipts. - Calculate revenue, costs, gross margin and estimated
profit. - Compare crop cycles and fields. - Export reports. - Show
cash-flow summaries. - Support multiple currencies only when needed.

Clearly distinguish recorded actuals from AI estimates.

## 5.13 Unified AI Farm Assistant

Features: - Natural-language text interface. - Voice input and optional
text-to-speech. - Support configured Indian languages. - Answer using
the user's authorised farm data. - Retrieve approved agricultural
knowledge. - Invoke relevant modules through controlled tools. - Explain
recommendations and cite knowledge sources. - Ask follow-up questions
when information is missing. - Create tasks or reminders only after user
confirmation. - Summarise farm status and recent events. - Escalate
uncertain or high-risk questions.

The assistant must respect the same user, farm, organisation and role
permissions as the rest of the application. It must never retrieve
another tenant's data.

------------------------------------------------------------------------

## 6. Cross-module intelligence

Create a shared context and event layer so modules can exchange
authorised information.

Example: 1. A crop scan creates a disease case. 2. The case references
the relevant farm, plot and crop cycle. 3. Weather intelligence
retrieves relevant recent conditions. 4. Soil intelligence retrieves
available test data. 5. Irrigation history provides context. 6. The AI
assistant produces a consolidated explanation. 7. An uncertain case is
sent to an expert. 8. Expert feedback becomes a verified case outcome,
subject to consent and quality review.

Use explicit data contracts and events rather than allowing modules to
query each other's private database tables arbitrarily.

------------------------------------------------------------------------

## 7. Monetisation and commercial requirements

The product must support multiple revenue streams without making the
free experience unusable.

### 7.1 Business models

**A. Farmer subscriptions** - Free plan with limited basic features. -
Premium plan with higher usage limits, history, alerts and advanced
insights. - Optional family/farm plans.

**B. B2B subscriptions** - FPO/cooperative plans. - Multi-farm and
multi-user dashboards. - Agricultural company plans. - Dairy/farm
operator plans. - Enterprise plans with integrations and support.

**C. Marketplace revenue** - Configurable seller commissions. - Paid
seller tools or listings, subject to applicable rules. - Clearly
disclosed fees.

**D. Services and hardware** - Sensor/device sales or referral
revenue. - Installation and maintenance. - Expert consultations or
service bookings. - Paid reports and integrations where justified.

### 7.2 Subscription and billing system

Implement: - Plans, prices, billing intervals and currencies. - Feature
entitlements and usage limits. - Free trials where configured. -
Subscription creation, renewal, upgrade, downgrade and cancellation. -
Payment-provider integration. - Webhook verification and idempotency. -
Invoice and receipt records. - Failed-payment and grace-period
handling. - Refund and dispute records. - Tax configuration and
compliant invoices. - Organisation billing and seat limits. - Admin
controls for plans and promotions.

Never trust payment success based only on a frontend redirect. Confirm
payment status through verified server-side provider events.

### 7.3 Usage metering

Track billable usage such as: - Number of crop scans. - AI assistant
requests. - Number of farms and plots. - Number of organisation
members. - Expert consultations. - Storage and report generation. -
API/integration usage.

Show users their plan, usage and limits before they incur charges.

### 7.4 Commercial analytics

Track: - Trial-to-paid conversion. - Monthly recurring revenue. - Churn
and renewal. - Customer acquisition source. - Cost per AI
scan/request. - Gross margin by plan. - Feature adoption. - Customer
support burden. - Measured customer outcomes.

Do not sell identifiable farm data or use it for unrelated advertising
without a lawful basis and clear, informed consent.

------------------------------------------------------------------------

## 8. Product plans and feature entitlements

Create a configurable entitlement system rather than hardcoding plan
checks throughout the application.

Illustrative plan structure:

  -----------------------------------------------------------------------
  Plan                    Intended user           Example access
  ----------------------- ----------------------- -----------------------
  Free Farmer             Individual farmer       Basic farm profile,
                                                  limited scans, basic
                                                  weather and records

  Farmer Plus             Active farmer           Higher scan limits,
                                                  irrigation insights,
                                                  history and alerts

  Farm Pro                Commercial farm         Multiple fields,
                                                  operations, inventory
                                                  and financial analytics

  FPO / Cooperative       Organisation            Member and farm
                                                  management, aggregate
                                                  dashboards and reports

  Enterprise              Large agricultural      Custom integrations,
                          business                access controls,
                                                  reporting and support
  -----------------------------------------------------------------------

Prices, limits and included features must be configurable from an admin
console and validated with customer research.

------------------------------------------------------------------------

## 9. Notifications and communication

Support: - In-app notifications. - Email. - SMS/OTP through a configured
provider. - Push notifications when mobile apps are released. - WhatsApp
Business integration only through approved APIs and consent.

Notification categories: - Weather and severe conditions. - Irrigation
reminders. - Crop-health case updates. - Expert responses. - Inventory
and task reminders. - Price alerts. - Subscription and payment
updates. - Security alerts.

Users must be able to control non-essential notifications. Critical
account-security notifications may be mandatory.

------------------------------------------------------------------------

## 10. Non-functional requirements

### 10.1 Security

-   Enforce TLS for network traffic.
-   Encrypt sensitive data at rest using managed encryption.
-   Use least-privilege service accounts.
-   Store secrets in a secret manager.
-   Validate and scan uploaded files.
-   Apply rate limits and abuse protection.
-   Protect against OWASP Top 10 risks.
-   Use secure headers and CSRF protection where applicable.
-   Maintain immutable or tamper-evident audit records for sensitive
    actions.
-   Perform dependency and vulnerability scanning.
-   Conduct security testing before public launch.
-   Back up data and test restoration.

### 10.2 Privacy and compliance

-   Provide a clear privacy notice and terms of service.
-   Obtain separate consent for optional location, camera, microphone,
    marketing and research uses.
-   Implement data access, correction, export and deletion workflows.
-   Define retention periods and deletion schedules.
-   Restrict staff access to customer data.
-   Maintain records of consent and privacy requests.
-   Review applicability of India's Digital Personal Data Protection Act
    and rules, IT requirements, consumer protection, e-commerce, tax and
    other relevant laws with qualified counsel.
-   Obtain parental/guardian handling rules if the product may be used
    by minors; preferably design the service for adult account holders
    initially.
-   Define cross-border data transfer and vendor-processing arrangements
    before using external AI providers.

### 10.3 Reliability and performance

-   Set measurable service-level objectives before launch.
-   Use background jobs for long-running AI analysis.
-   Show upload and processing status.
-   Retry transient failures safely.
-   Use idempotency for payment and job operations.
-   Cache suitable read-heavy information.
-   Monitor API latency, errors, job queues and provider outages.
-   Degrade gracefully when external weather, map or AI services are
    unavailable.

### 10.4 Accessibility and usability

-   Mobile-first responsive interface.
-   Large touch targets and readable typography.
-   Simple language and clear icons.
-   Language selection.
-   Screen-reader labels and keyboard support.
-   Clear empty, loading, error and offline states.
-   Avoid requiring technical agricultural vocabulary.
-   Support low-bandwidth operation and compressed image uploads.

### 10.5 Scalability

-   Modular backend boundaries.
-   Stateless API services where practical.
-   Background worker scaling.
-   Object storage for images and documents.
-   Database indexing and tenant-aware query design.
-   Monitoring of model inference cost and latency.
-   Model versioning and rollback.

------------------------------------------------------------------------

## 11. Suggested technical architecture

The exact stack can evolve, but use stable interfaces and avoid coupling
the frontend directly to AI providers.

### Web frontend

-   React.
-   TypeScript.
-   Vite or an appropriate React framework.
-   Tailwind CSS.
-   Accessible component library.
-   Progressive Web App capabilities where useful.
-   API client with typed request/response contracts.

### Mobile frontend (later)

-   React Native with Expo.
-   Reuse backend APIs and shared validation/types where practical.
-   Native camera, location, notifications and offline capabilities.
-   Do not duplicate business rules in mobile clients.

### Backend

-   Python with FastAPI.
-   Modular monolith initially, with clear domain boundaries.
-   REST APIs with OpenAPI documentation.
-   Background jobs using Celery/RQ or an equivalent queue.
-   Redis for caching, rate limiting and job coordination where
    appropriate.

### Data

-   PostgreSQL as primary relational database.
-   PostGIS for geospatial queries.
-   Object storage for photographs, reports and documents.
-   Redis for cache/queue use.
-   Optional vector database or PostgreSQL vector extension for
    retrieval.
-   Analytics warehouse later when usage justifies it.

### AI services

-   Separate inference interfaces for crop vision, forecasting and
    language models.
-   PyTorch and OpenCV for computer vision.
-   Scikit-learn / gradient-boosting methods for suitable tabular
    prediction tasks.
-   Time-series models where validated.
-   Retrieval-augmented generation over approved agricultural knowledge.
-   Model registry, evaluation datasets and model version tracking.

### External integrations

Use provider adapters so providers can be replaced: - Weather data. -
Market/mandi data. - Maps/geocoding. - SMS and email. - Payment
gateway. - Identity providers. - Agricultural institution directory. -
IoT/sensor platforms. - Translation and speech services.

Check API licences, commercial usage rights, data freshness, geographic
coverage, cost and attribution obligations before integration.

------------------------------------------------------------------------

## 12. High-level domain data model

Design a relational schema with tenant isolation and explicit ownership.

Core entities: - `users` - `user_profiles` - `auth_identities` -
`sessions` - `mfa_methods` - `organisations` - `organisation_members` -
`roles` - `permissions` - `farms` - `farm_members` - `fields` -
`crop_cycles` - `crop_catalog` - `farm_events` -
`weather_observations` - `weather_forecasts` - `soil_tests` -
`irrigation_records` - `crop_scans` - `disease_cases` -
`case_attachments` - `expert_profiles` - `expert_assignments` -
`support_centres` - `directory_verifications` - `livestock_groups` -
`animals` - `livestock_events` - `market_prices` - `yield_predictions` -
`tasks` - `inventory_items` - `inventory_movements` - `suppliers` -
`expenses` - `income_records` - `marketplace_listings` - `orders` -
`payments` - `subscriptions` - `plans` - `entitlements` -
`usage_records` - `notifications` - `consents` - `audit_logs` -
`support_tickets` - `model_versions` - `model_feedback`

Requirements: - Use UUIDs or other non-guessable identifiers for
externally exposed records. - Add `created_at`, `updated_at` and
appropriate actor fields. - Use tenant/organisation ownership fields
where relevant. - Add database constraints and indexes. - Define
deletion and retention behaviour. - Keep payment records and audit
events appropriately protected. - Use row-level security where
appropriate as defence in depth, in addition to application
authorisation.

------------------------------------------------------------------------

## 13. API requirements

Version APIs, for example `/api/v1`.

Example endpoint groups:

### Authentication

-   `POST /auth/register`
-   `POST /auth/verify-email`
-   `POST /auth/send-otp`
-   `POST /auth/verify-otp`
-   `POST /auth/login`
-   `POST /auth/refresh`
-   `POST /auth/logout`
-   `POST /auth/logout-all`
-   `POST /auth/forgot-password`
-   `POST /auth/reset-password`
-   `GET /auth/sessions`
-   `DELETE /auth/sessions/{session_id}`

### Farms

-   `GET /farms`
-   `POST /farms`
-   `GET /farms/{farm_id}`
-   `PATCH /farms/{farm_id}`
-   `POST /farms/{farm_id}/members`
-   `GET /farms/{farm_id}/fields`
-   `POST /farms/{farm_id}/fields`

### Crop health

-   `POST /crop-scans`
-   `GET /crop-scans/{scan_id}`
-   `POST /disease-cases`
-   `GET /disease-cases/{case_id}`
-   `POST /disease-cases/{case_id}/attachments`
-   `POST /disease-cases/{case_id}/request-review`
-   `POST /disease-cases/{case_id}/feedback`

### Experts and support centres

-   `GET /support-centres`
-   `GET /experts`
-   `POST /expert-cases/{case_id}/assign`
-   `POST /expert-cases/{case_id}/assessment`
-   `PATCH /expert-cases/{case_id}/status`

### Other modules

-   `/irrigation`
-   `/weather`
-   `/soil-tests`
-   `/market-prices`
-   `/yield-predictions`
-   `/livestock`
-   `/tasks`
-   `/inventory`
-   `/finance`
-   `/marketplace`
-   `/assistant`
-   `/notifications`
-   `/subscriptions`
-   `/payments`
-   `/organisations`
-   `/admin`

These are illustrative API groups, not a final OpenAPI contract. Define
request schemas, response schemas, pagination, error formats, permission
requirements and idempotency behaviour for every endpoint.

------------------------------------------------------------------------

## 14. AI data, evaluation and governance

### 14.1 Data sourcing

-   Use appropriately licensed public datasets, research datasets and
    partner-provided data.
-   Record source, licence, geography, crop, labels and collection
    conditions.
-   Do not assume a research dataset permits commercial use.
-   Obtain consent for user-submitted images and define whether they may
    be used for model improvement.
-   Remove or protect personal and precise location information where
    not needed.
-   Have agricultural experts review high-value training labels.

### 14.2 Model evaluation

For every model, document: - Intended use. - Supported crops, regions
and conditions. - Training and validation data. - Class balance and
known gaps. - Precision, recall and confusion matrix. - Calibration and
uncertainty performance. - Performance across lighting, camera quality
and geography. - False-positive and false-negative risks. - Model
version and release date. - Monitoring and rollback plan.

### 14.3 Unknown detection

Use calibrated confidence, out-of-distribution detection and
image-quality checks. Thresholds must be validated per crop and use
case. Low confidence must trigger clarification or human review, not a
forced diagnosis.

### 14.4 Feedback loop

-   Collect user feedback separately from verified expert labels.
-   Do not automatically treat a user's selection as ground truth.
-   Review expert corrections before training use.
-   Version datasets and models.
-   Test for regression before deployment.
-   Maintain a model change log.

### 14.5 AI assistant governance

-   Use approved knowledge sources and track source versions.
-   Show source references for material agricultural guidance.
-   Prevent prompt injection from uploaded documents or retrieved
    content.
-   Restrict tool access through explicit permissions.
-   Require confirmation for actions that change records, create orders
    or spend money.
-   Keep an audit trail of consequential AI-assisted actions.

------------------------------------------------------------------------

## 15. Admin console requirements

The platform needs a secure web-based administration console.

Capabilities: - User and organisation management. - Role and permission
management. - Account suspension and recovery. - Expert verification and
directory management. - Disease case oversight and escalation. -
Knowledge source management. - Model version and deployment status. -
Subscription and entitlement configuration. - Payment and refund record
review. - Marketplace moderation. - Support ticket management. -
Notification templates. - Usage, revenue and operational analytics. -
Audit log search. - Privacy request management.

All admin routes must require server-side permissions and stronger
authentication. Sensitive actions must be logged with actor, timestamp,
reason and affected record.

------------------------------------------------------------------------

## 16. Reporting and analytics

### Farmer dashboard

-   Active farms and fields.
-   Crop cycles and activity timeline.
-   Recent scans and open cases.
-   Irrigation and weather alerts.
-   Market watchlist.
-   Expense, income and inventory summaries.
-   Pending tasks.

### FPO / business dashboard

-   Number of participating farms.
-   Crop and acreage distribution.
-   Open disease cases.
-   Aggregate crop-health trends.
-   Expected production, with uncertainty.
-   Input and inventory summaries.
-   Farm activity and operational exceptions.
-   Reports and exports.

### Platform business dashboard

-   Active users and organisations.
-   Paid subscriptions and renewals.
-   Revenue and refunds.
-   Usage and AI inference costs.
-   Feature adoption.
-   Retention and churn.
-   Support volume.
-   Service health and errors.

Only show aggregated or individual data according to permissions and
consent.

------------------------------------------------------------------------

## 17. Testing requirements

### Automated tests

-   Unit tests for business logic.
-   API integration tests.
-   Authentication and authorisation tests.
-   Cross-tenant isolation tests.
-   Payment webhook and idempotency tests.
-   File upload security tests.
-   AI service contract tests.
-   Database migration tests.
-   Notification tests.

### Manual and field tests

-   Farmers using low-end Android devices.
-   Poor network and interrupted upload scenarios.
-   Different lighting and camera conditions.
-   Regional language usability.
-   Incorrect or incomplete farm information.
-   Expert case escalation.
-   Payment failure and cancellation.
-   Account recovery.
-   Accessibility checks.

### Release gates

Do not launch a module publicly until: - Its supported scope is
documented. - Its data sources and licences are checked. - Its core
workflows pass tests. - Its security and permissions are reviewed. - Its
failure states are usable. - Its customer support process exists. - Any
AI claims are supported by evaluation.

------------------------------------------------------------------------

## 18. Delivery roadmap

Build the complete product architecture, but validate the market and
release modules incrementally.

### Stage 0 --- Discovery and validation

-   Interview farmers, FPOs, experts and agricultural businesses.
-   Select one initial geography and a small crop set.
-   Identify a high-value recurring problem.
-   Validate willingness to pay.
-   Confirm data and API access.
-   Define pilot success metrics.

### Stage 1 --- Secure platform foundation

-   Web app shell and responsive design.
-   Registration, verification, login and account recovery.
-   RBAC and organisation tenancy.
-   Farmer profiles, farms and fields.
-   Consent, audit logs and admin console.
-   Subscription and entitlement foundations.
-   Monitoring, backups and deployment pipeline.

### Stage 2 --- Crop Health / Plant Doctor

-   Image upload and quality checks.
-   Initial validated crop/disease coverage.
-   Preliminary assessment and uncertainty.
-   Case history and follow-up.
-   Expert directory and escalation workflow.
-   Expert review interface.

### Stage 3 --- Farm environment intelligence

-   Weather integration.
-   Soil-test records.
-   Irrigation recommendations.
-   Notifications and alerts.

### Stage 4 --- Market and production intelligence

-   Market price information.
-   Historical trends.
-   Yield prediction with uncertainty.
-   Market watchlists.

### Stage 5 --- Farm business tools

-   Operations and task management.
-   Inventory.
-   Expenses and income.
-   Profitability dashboards.

### Stage 6 --- Livestock intelligence

-   Animal and herd records.
-   Health and activity history.
-   Optional sensor integrations.
-   Expert referral.

### Stage 7 --- Marketplace and B2B

-   Listings and enquiries.
-   Orders and compliant payments.
-   FPO dashboards.
-   Organisation billing and reports.

### Stage 8 --- Unified assistant and mobile apps

-   Farm-aware AI assistant.
-   Voice and language support.
-   Controlled actions and knowledge retrieval.
-   React Native mobile apps.
-   Push notifications and selected offline workflows.

The sequence may change based on pilot feedback and customer demand.

------------------------------------------------------------------------

## 19. Initial launch scope

A commercially responsible first release should not attempt to launch
every AI capability simultaneously.

Recommended first pilot: 1. Secure authentication and user profiles. 2.
Farm and field registration. 3. Crop Health / Plant Doctor for a small
validated crop set. 4. Unknown-case escalation and verified expert
directory. 5. Weather alerts. 6. Basic irrigation guidance. 7. Case
history and follow-up. 8. Basic subscription entitlements. 9. Admin
console and support workflow.

This is still a substantial product. Validate it with real farmers and
agricultural experts before investing in the remaining modules.

------------------------------------------------------------------------

## 20. Launch acceptance checklist

### Identity and security

-   [ ] Registration and verification work.
-   [ ] Login, logout and session revocation work.
-   [ ] Password reset is secure.
-   [ ] MFA is available for privileged accounts.
-   [ ] RBAC is enforced by the backend.
-   [ ] Cross-user and cross-organisation access tests pass.
-   [ ] Admin actions are audited.
-   [ ] Privacy and consent controls work.

### Core farm platform

-   [ ] Users can create and manage farms and fields.
-   [ ] Multiple farms per user are supported.
-   [ ] Crop cycles and farm timelines work.
-   [ ] Mobile responsive experience is usable.

### Plant Doctor

-   [ ] Images are validated and stored securely.
-   [ ] Supported crop/disease scope is visible.
-   [ ] Uncertain cases are not forced into a diagnosis.
-   [ ] Expert escalation works.
-   [ ] Support-centre information is verified and dated.
-   [ ] Follow-up and expert feedback are recorded.

### Commercial

-   [ ] Plans and entitlements are configurable.
-   [ ] Payment status is verified server-side.
-   [ ] Invoices, cancellations and refunds are handled.
-   [ ] Usage limits are enforced.
-   [ ] Customer support and billing policies are published.

### Operations

-   [ ] Backups and restoration are tested.
-   [ ] Monitoring and error reporting are active.
-   [ ] AI model versions can be rolled back.
-   [ ] External provider outages are handled.
-   [ ] Terms, privacy policy and applicable legal reviews are complete.

------------------------------------------------------------------------

## 21. Important product decisions to preserve

1.  Authentication and authorisation are foundational, not optional
    add-ons.
2.  One account may belong to multiple farms and organisations.
3.  Organisation data must be tenant-isolated.
4.  Every AI result must be linked to its inputs, timestamp and
    model/source version.
5.  The plant disease feature must support uncertainty and expert
    escalation.
6.  The support-centre directory must use verified sources and show
    verification dates.
7.  The app must not claim that an unfamiliar symptom is a globally new
    disease.
8.  AI recommendations must not replace qualified agricultural or
    veterinary professionals for high-risk decisions.
9.  All paid functionality must use server-side entitlements.
10. Payment success must be verified by the backend.
11. User-submitted data must not be reused for model training without an
    appropriate lawful basis and clear consent.
12. The web application and future mobile applications must use the same
    secured backend APIs.
13. Build a modular monolith first; split services only when scale and
    operational needs justify it.
14. Prioritise measurable farmer and business outcomes over the number
    of AI features.

------------------------------------------------------------------------

## 22. Definition of the finished product

AgriMind AI is considered ready for commercial launch when it provides:

-   A secure, authenticated, multi-role platform.
-   Farmer, farm, field and crop-cycle management.
-   A validated crop-health workflow with transparent uncertainty.
-   Unknown-case handling and verified expert escalation.
-   Irrigation, soil, weather and market intelligence within documented
    coverage.
-   Livestock and farm business modules as they pass their release
    gates.
-   A unified assistant that respects data permissions.
-   Configurable subscriptions, billing and usage entitlements.
-   B2B organisation management and dashboards.
-   An auditable admin console.
-   Privacy, security, support, monitoring and backup processes.
-   A responsive web experience and a backend ready for mobile clients.
-   Evidence from real customer pilots that the product solves problems
    customers will pay to solve.

**Final product goal:** Build a trusted agriculture intelligence and
management business --- not merely an AI chatbot or a set of
disconnected prediction tools.
