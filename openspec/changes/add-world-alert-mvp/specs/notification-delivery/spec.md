# Spec Delta: notification-delivery

## Purpose

Delivers pending notifications through pluggable channels (email and Slack in the MVP), keeps user-entered destinations safe, records every delivery attempt, and retries failures across dispatch runs.

## ADDED Requirements

### Requirement: Channel contract and registry
Each channel SHALL be registered in code under a unique key and SHALL provide a label, destination validation, destination masking and sending. The channels offered to users and used by dispatch SHALL come from the registry, so a new channel needs no change to matching, dispatch, the user UI or the admin.

#### Scenario: Dummy third channel works end to end
- **WHEN** a test registers a dummy channel with key `dummy`, creates an active disasters alert with channel `dummy`, and ingest plus dispatch run on fixtures containing a severe disasters event
- **THEN** the dummy channel's send is called with that alert's destination, the notification is `sent`, and no core module was modified

#### Scenario: Registered channel appears in the alert form
- **WHEN** the dummy channel is registered and a logged-in user opens the create-alert form
- **THEN** the channel choices include `email`, `slack` and `dummy`

### Requirement: Email destinations restricted to the company domain
The email channel SHALL accept only a syntactically valid address whose domain equals the configured company domain, compared case-insensitively. Subdomains and other domains SHALL be rejected.

#### Scenario: Company address accepted
- **WHEN** the company domain is `example.com` and a user enters `Ana@Example.com`
- **THEN** the destination is accepted

#### Scenario: Foreign or look-alike domain rejected
- **WHEN** the company domain is `example.com` and a user enters `ana@other.example`, `ana@example.com.evil.example` or `ana@sub.example.com`
- **THEN** each is rejected with a validation error and no alert is saved

### Requirement: Slack webhook destinations restricted to allowlisted HTTPS hosts
The Slack channel SHALL accept only a URL whose hostname is in the configured allowlist (default `hooks.slack.com`), in every configuration. The scheme SHALL be `https`, on the default port (none or 443) for non-loopback hosts (C-029); plain `http` SHALL be accepted only when the host is `127.0.0.1` or `localhost` and that host is in the allowlist. The default allowlist contains no loopback host; only the demo and tests add `127.0.0.1`.

#### Scenario: Real Slack webhook accepted
- **WHEN** a user enters `https://hooks.slack.com/services/T000/B000/XXXXabcd`
- **THEN** the destination is accepted

#### Scenario: SSRF to cloud metadata rejected
- **WHEN** a user enters `http://169.254.169.254/latest/meta-data/` or `https://169.254.169.254/`
- **THEN** each is rejected with a validation error and no alert is saved

#### Scenario: Non-allowlisted, non-HTTPS or disguised hosts rejected
- **WHEN** a user enters `http://hooks.slack.com/services/x`, `https://evil.example/hook`, `https://hooks.slack.com.evil.example/x` or `https://hooks.slack.com@evil.example/x`
- **THEN** each is rejected with a validation error

#### Scenario: Non-standard port rejected
- **WHEN** a user enters `https://hooks.slack.com:8443/services/x`
- **THEN** it is rejected; `https://hooks.slack.com:443/services/x` is accepted

#### Scenario: Local mock only when allowlisted
- **WHEN** a user enters `http://127.0.0.1:8765/hook`
- **THEN** it is accepted if `127.0.0.1` is in the allowlist and rejected otherwise

#### Scenario: Default settings reject loopback
- **WHEN** the app runs with default settings (`DEBUG` on, no Slack env vars) and a user enters `http://127.0.0.1:8000/admin/` or `http://localhost:6379/`
- **THEN** each is rejected with a validation error

### Requirement: Slack delivery does not follow redirects
The Slack channel SHALL POST a JSON body with a `text` field to the validated URL with a timeout and SHALL NOT follow HTTP redirects; a redirect or any non-2xx response SHALL count as a failed attempt.

#### Scenario: Redirect is a failure
- **WHEN** the webhook endpoint answers a delivery with HTTP 302 to another host
- **THEN** the redirect target is not requested and the attempt is recorded as failed

### Requirement: Destination masking
Wherever a destination is displayed outside the alert owner's create form (admin lists and detail pages, the user's alert list, delivery errors, logs), it SHALL be masked. Slack URLs SHALL show only the host and the last 4 characters; email addresses SHALL show the first character of the local part and the full domain.

#### Scenario: Slack URL masked
- **WHEN** the destination `https://hooks.slack.com/services/T000/B000/XXXXabcd` is masked
- **THEN** the result is `hooks.slack.com/…abcd`

#### Scenario: Email masked
- **WHEN** the destination `ana@example.com` is masked
- **THEN** the result is `a***@example.com`

#### Scenario: Error text never contains the raw destination
- **WHEN** a Slack send fails with an exception whose message contains the full webhook URL
- **THEN** the stored delivery-attempt error contains the masked form and not the full URL

### Requirement: Concurrent dispatch sends each notification at most once
Dispatch SHALL claim a pending notification (atomically changing it from `pending` to `sending`) before sending it, and SHALL skip a notification another run has already claimed. A notification left `sending` by a crashed run SHALL NOT be retried automatically.

#### Scenario: Two dispatch runs over the same pending row
- **WHEN** a notification is pending and two dispatch calls process it one after the other, where the second one still holds the row from its pending-notification query
- **THEN** exactly one send reaches the channel and exactly one delivery attempt is recorded

### Requirement: Dispatch records every attempt
Dispatch SHALL process pending notifications oldest first, call the alert's channel, and record one delivery attempt per send with its number, time, success flag and masked error. A successful attempt SHALL set the notification to `sent` with a sent time.

#### Scenario: Successful email delivery
- **WHEN** a pending notification for an email alert is dispatched in tests
- **THEN** one message is in the test mail outbox addressed to the alert destination, containing the event title, severity label and link, the notification is `sent`, and one successful attempt is recorded

#### Scenario: Successful Slack delivery
- **WHEN** a pending notification for a Slack alert pointing at a local mock webhook is dispatched
- **THEN** the mock receives one JSON POST whose `text` contains the event title, and the notification is `sent`

### Requirement: Retry across runs, then fail
A failed send SHALL increment the notification's attempt count and leave it `pending` for the next dispatch run until the maximum attempts (default 3) is reached, after which it SHALL be `failed`. Dispatch SHALL NOT sleep or retry within a run.

#### Scenario: Three failures lead to failed
- **WHEN** a Slack endpoint always returns HTTP 500 and dispatch runs three times
- **THEN** after runs 1 and 2 the notification is `pending` with attempts 1 and 2, after run 3 it is `failed` with attempts 3, exactly three failed attempts are recorded, and a fourth run makes no further attempt

#### Scenario: Recovery on a later run
- **WHEN** the first send fails and the second dispatch run succeeds
- **THEN** the notification is `sent` with two recorded attempts, the first failed and the second ok

### Requirement: Dispatch skips notifications of inactive alerts or users
Dispatch SHALL NOT send a pending notification whose alert or user is inactive; it SHALL set such a notification to the terminal status `skipped` with no attempt recorded, so a later reactivation never sends stale notifications.

#### Scenario: Alert deactivated before dispatch
- **WHEN** a notification is pending and its alert is deactivated before dispatch runs
- **THEN** no message is sent, no attempt is recorded and the notification is `skipped`

#### Scenario: Reactivation does not send stale notifications
- **WHEN** a notification was `skipped` because its alert was inactive, the alert is reactivated and dispatch runs again
- **THEN** nothing is sent for that notification

### Requirement: Unknown channel is a recorded failure
If an alert's channel key is not in the registry at dispatch time, the attempt SHALL be recorded as failed with an "unknown channel" error and follow the normal retry rule.

#### Scenario: Channel removed from code
- **WHEN** a pending notification's alert has channel key `pager` that is not registered and dispatch runs
- **THEN** a failed attempt with an "unknown channel" error is recorded and other notifications are still dispatched
