# Spec Delta: admin-console

## Purpose

Gives staff an admin view to observe what the system ingested and delivered, moderate users, alerts and sources, and edit the organisation-wide importance rules.

## ADDED Requirements

### Requirement: Staff-only access
The admin console SHALL be accessible only to active staff users. Non-staff users and anonymous clients SHALL NOT see any admin page. The seeded admin role SHALL be a superuser, so it has every model permission.

#### Scenario: Non-staff user denied
- **WHEN** a logged-in active user without staff status requests the admin index or the event list
- **THEN** they are redirected to the admin login page and no admin data is shown

#### Scenario: Staff user allowed
- **WHEN** the seeded `admin` user (superuser) requests the admin index
- **THEN** the response is 200 and lists events, notifications, delivery attempts, alerts, users, source settings and importance rules

### Requirement: Read-only observation of events and deliveries
Events, notifications and delivery attempts SHALL be visible but not addable, editable or deletable in the admin. Lists SHALL be filterable: events by category, source and severity; notifications by status and channel; delivery attempts by success.

#### Scenario: Filter failed deliveries
- **WHEN** a staff user opens the delivery-attempt list filtered to unsuccessful attempts
- **THEN** only failed attempts are listed, each with its masked error

#### Scenario: Events cannot be edited
- **WHEN** a staff user posts a change to an event through the admin
- **THEN** the event is unchanged

### Requirement: Masked destinations in the admin
Every admin page that shows an alert destination, including alert, notification and delivery-attempt lists and detail pages, SHALL show it masked. The text representation of alerts and notifications SHALL NOT contain the destination, because the admin uses it for related objects, confirmations and the action log.

#### Scenario: Destination absent from related-object displays
- **WHEN** a staff user opens the notification detail page and the delivery-attempt list for a Slack alert with destination `https://hooks.slack.com/services/T000/B000/XXXXabcd`, and deactivates that alert through the alert list's editable `active` field
- **THEN** none of these pages, nor the admin action log entry, contains `T000/B000/XXXXabcd`

#### Scenario: Slack URL hidden in alert list
- **WHEN** a staff user opens the alert list containing a Slack alert with destination `https://hooks.slack.com/services/T000/B000/XXXXabcd`
- **THEN** the page contains `hooks.slack.com/…abcd` and does not contain `T000/B000/XXXXabcd`

### Requirement: Moderation toggles
Staff SHALL be able to activate and deactivate users (the user form's active flag), alerts and sources (editable `active` / `enabled` fields in the lists) using the admin's built-in editing, with no custom actions. Deactivation SHALL take effect on the next ingest or dispatch.

#### Scenario: Deactivate an alert
- **WHEN** a staff user unticks `active` for an alert in the alert list, saves, and an important matching event is then ingested
- **THEN** the alert is inactive and no notification is created for it

#### Scenario: Disable a source
- **WHEN** a staff user unticks `enabled` for the `fixture_markets` source setting, saves, and ingest runs
- **THEN** no market events are ingested

#### Scenario: Sources listed on a fresh install
- **WHEN** the database has just been migrated and no ingest has run yet
- **THEN** the source-setting list shows one enabled row per registered source, so staff can disable a source or run "ingest now" before the first ingest

### Requirement: Importance rule editing
Staff SHALL be able to edit each category's rule (minimum severity 1–4, enabled flag). Edits SHALL record the editing user and time and apply to events evaluated afterwards.

#### Scenario: Lower a threshold
- **WHEN** a staff user changes the `markets` rule minimum severity from 3 to 2 and a markets event of severity 2 is then ingested with a matching active alert
- **THEN** the rule shows the staff user as last editor and a notification is created

#### Scenario: Out-of-range severity rejected
- **WHEN** a staff user submits a minimum severity of 5
- **THEN** the form shows a validation error and the rule is unchanged

### Requirement: Fixed rule set and disabled-rule warning
The admin SHALL NOT allow adding or deleting importance rules: there is exactly one seeded rule per category, and only its minimum severity and enabled flag are editable. The importance-rule list SHALL show a warning naming every category that has no enabled rule.

#### Scenario: Rules cannot be added or deleted
- **WHEN** a staff user opens the importance-rule list
- **THEN** no add button or delete action is offered, and a POST to the rule's add or delete URL is refused

#### Scenario: Disabled rule warned
- **WHEN** the `news` rule is disabled and a staff user opens the importance-rule list
- **THEN** the page shows a warning that names `news` and states that its events will not alert

### Requirement: Ingest-now action
Staff SHALL be able to run ingest plus dispatch for selected sources from the source-setting list, and SHALL see the run's report as an admin message.

#### Scenario: Ingest now on fixtures
- **WHEN** a staff user runs "ingest now" on the `usgs` source setting with the recorded fixture
- **THEN** USGS events exist, the source's last run time is set, and a message with the created-event count is shown

#### Scenario: View-only staff cannot run ingest now
- **WHEN** a staff user who has only the view permission on source settings opens the source-setting list or posts the "ingest now" action
- **THEN** the action is not offered and nothing is ingested or dispatched (C-029)

### Requirement: Dev seed users
The `seed` command SHALL create the `admin` superuser and the regular user `ana` (`ana@example.com`) idempotently. Outside DEBUG it SHALL refuse to run while either seed password is still a built-in dev default, so no deployment gets a superuser with a publicly known password (R-015).

#### Scenario: Seed in development
- **WHEN** `seed` runs twice with DEBUG on
- **THEN** exactly the users `admin` (superuser, staff) and `ana` (not staff) exist

#### Scenario: Seed refuses dev passwords outside DEBUG
- **WHEN** `seed` runs with DEBUG off and no seed passwords set
- **THEN** it fails with an error and creates no user
