# Spec Delta: alert-management

## Purpose

Lets a logged-in user set up and remove their own alerts, each one a category plus a channel plus a single destination validated by that channel.

## ADDED Requirements

### Requirement: Authentication required
The alert pages SHALL be available only to logged-in active users. Anonymous requests SHALL be redirected to the login page. Users SHALL log in with username and password and log out with a POST request.

#### Scenario: Anonymous access redirected
- **WHEN** an anonymous client requests `/alerts/`
- **THEN** the response redirects to the login page

#### Scenario: Login then list
- **WHEN** a seeded user logs in with valid credentials
- **THEN** they are redirected to `/alerts/` and see their own alerts

### Requirement: List my alerts
The alert list SHALL show only the current user's alerts, with category, channel label, masked destination and active state.

#### Scenario: Other users' alerts hidden
- **WHEN** user A and user B each have an alert and user A opens `/alerts/`
- **THEN** only user A's alert is listed, and its Slack destination is shown masked

### Requirement: Create an alert
A user SHALL create an alert by choosing a category, a registered channel and one destination. The destination SHALL be validated by the chosen channel; invalid input SHALL re-show the form with the channel's error and save nothing. A new alert SHALL be active and owned by the current user.

#### Scenario: Valid email alert
- **WHEN** user A submits category `disasters`, channel `email`, destination `ana@example.com` with company domain `example.com`
- **THEN** one active alert owned by user A with those values exists and the user is redirected to the list

#### Scenario: Invalid Slack destination
- **WHEN** user A submits channel `slack` with destination `http://169.254.169.254/`
- **THEN** the form is shown again with a validation error and no alert is created

#### Scenario: Owner cannot be forged
- **WHEN** user A submits the create form with an extra `user` field set to user B's id
- **THEN** the created alert is owned by user A

#### Scenario: Duplicate alert rejected
- **WHEN** user A already has an alert with the same category, channel and destination and submits it again
- **THEN** the form is shown again with an error and no second alert is created; the same destination for another category is allowed (R-018)

### Requirement: Turn my alert on or off
A user SHALL switch one of their own alerts off and on again with a POST request; an alert that is off is never matched. Alerts are never deleted from the user UI, so delivery history is always kept. Toggling another user's alert SHALL return 404 and change nothing; a GET request SHALL NOT change anything.

#### Scenario: Switch own alert off and on
- **WHEN** user A posts the toggle action for their own active alert, then posts it again
- **THEN** the alert is inactive after the first post and active after the second, and it stays in user A's list throughout

#### Scenario: Toggle someone else's alert
- **WHEN** user A posts the toggle action for user B's alert id
- **THEN** the response is 404 and user B's alert is unchanged

#### Scenario: GET does not toggle
- **WHEN** user A sends a GET request to the toggle URL of their own alert
- **THEN** the alert is unchanged
