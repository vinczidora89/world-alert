# Spec Delta: alert-matching

## Purpose

Decides which stored events matter: first whether an event is important at all (one organisation-wide rule per category), then which users' alerts it is relevant to, and records at most one pending notification per alert and event.

## ADDED Requirements

### Requirement: Importance by category rule
An event SHALL be important only if an importance rule exists for its category, that rule is enabled, and the event's severity is greater than or equal to the rule's minimum severity. Rules apply to events evaluated after the rule change; past events are not re-checked.

#### Scenario: Severity at the threshold
- **WHEN** the `disasters` rule is enabled with minimum severity 3 and a disasters event of severity 3 is evaluated
- **THEN** the event is important and matching continues to relevance

#### Scenario: Severity below the threshold
- **WHEN** the `disasters` rule is enabled with minimum severity 3 and a disasters event of severity 2 is evaluated
- **THEN** no notification is created for it

### Requirement: Missing or disabled rule fails closed
If a category has no importance rule, or its rule is disabled, events in that category SHALL NOT be considered important and SHALL NOT produce notifications.

#### Scenario: Missing rule
- **WHEN** the `markets` rule is deleted and a markets event of severity 4 is evaluated
- **THEN** no notification is created for it

#### Scenario: Disabled rule
- **WHEN** the `news` rule is disabled and a news event of severity 4 is evaluated
- **THEN** no notification is created for it

### Requirement: Seeded default rules
A fresh installation SHALL contain one enabled importance rule per category with minimum severity 3 (severe).

#### Scenario: Fresh database
- **WHEN** migrations run on an empty database
- **THEN** exactly three enabled rules exist, for `news`, `markets` and `disasters`, each with minimum severity 3

### Requirement: Relevance to active alerts of active users
An important event SHALL be relevant to every alert that is active, belongs to an active user, and has the event's category. Relevance SHALL be computed as an ordered list of independent stages, starting from all alerts. The category filter SHALL itself be a stage, and importance SHALL be a single replaceable function, so further filters or another importance evaluator can be added without changing the other part.

#### Scenario: Matching alerts receive notifications
- **WHEN** an important disasters event is evaluated and user A has an active disasters email alert and an active disasters Slack alert
- **THEN** two pending notifications are created, one per alert

#### Scenario: Inactive alert is skipped
- **WHEN** an important disasters event is evaluated and user A's disasters alert is inactive
- **THEN** no notification is created for that alert

#### Scenario: Inactive user is skipped
- **WHEN** an important disasters event is evaluated and user B, whose account is inactive, has an active disasters alert
- **THEN** no notification is created for user B's alert

#### Scenario: Other categories are not notified
- **WHEN** an important disasters event is evaluated and user A has only a news alert
- **THEN** no notification is created for user A

#### Scenario: Extra relevance stage can filter
- **WHEN** a test appends a relevance stage that drops all alerts of user A, and an important event matching user A's and user C's alerts is evaluated
- **THEN** only user C's alert gets a notification, with no change to the importance stage

### Requirement: At most one notification per alert and event
The system SHALL hold at most one notification per (alert, event) pair, enforced by the database, so repeated or revised evaluations never duplicate a delivery.

#### Scenario: Re-evaluating the same event
- **WHEN** an important event is evaluated twice for the same active alert
- **THEN** exactly one notification exists for that (alert, event)

### Requirement: Revision upgrade notifies once, downgrade sends nothing
When a revised event's severity crosses the importance threshold upward, matching alerts SHALL receive one notification. A revision that lowers severity SHALL NOT create notifications or retractions, and a further upgrade of an already-notified event SHALL NOT notify again.

#### Scenario: Upgrade past the threshold
- **WHEN** a disasters event is first ingested at severity 2 (no notification) and later revised to severity 3 with an active disasters alert present
- **THEN** exactly one notification for that alert and event is created on the revision

#### Scenario: Upgrade of an already-notified event
- **WHEN** an event already notified at severity 3 is revised to severity 4
- **THEN** no additional notification is created for the same alert

#### Scenario: Downgrade
- **WHEN** an event at severity 3 is revised to severity 2
- **THEN** no new notification is created and existing notifications are unchanged

### Requirement: No backfill for new alerts
An alert SHALL only receive notifications for events evaluated after the alert was created.

#### Scenario: Alert created after the event
- **WHEN** an important event was ingested before user A created a matching alert, and ingest runs again on unchanged fixtures
- **THEN** no notification is created for the new alert
