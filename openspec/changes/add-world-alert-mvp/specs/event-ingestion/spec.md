# Spec Delta: event-ingestion

## Purpose

Brings world events into the system from pluggable sources, normalises each one to a category and a 4-level severity, and stores it exactly once per source identity so downstream matching is idempotent.

## ADDED Requirements

### Requirement: Normalised severity scale
Every stored event SHALL carry a category (`news`, `markets` or `disasters`) and a severity on one 4-level scale: 1 minor, 2 moderate, 3 severe, 4 extreme. Each source SHALL map its native signal onto this scale using the mapping tables in design.md.

#### Scenario: USGS magnitude maps to severity
- **WHEN** the USGS source reads earthquakes with magnitudes 4.6, 5.0, 6.7 and 7.0
- **THEN** the stored events have severities 1, 2, 3 and 4 respectively, all with category `disasters`

#### Scenario: USGS event with no magnitude
- **WHEN** a USGS feature has `mag` = null
- **THEN** the event is stored with severity 1 (minor)

#### Scenario: Disaster fixture alert level maps to severity
- **WHEN** the disaster fixture contains events with `alert_level` green, yellow, orange and red
- **THEN** the stored events have severities 1, 2, 3 and 4 respectively

#### Scenario: Market fixture move maps to severity using the absolute value
- **WHEN** the market fixture contains moves of +1.9 %, -2.0 %, +5.0 % and -10.0 %
- **THEN** the stored events have severities 1, 2, 3 and 4 respectively, with category `markets`

#### Scenario: News fixture priority maps to severity
- **WHEN** the news fixture contains items with `priority` routine, notable, major and breaking
- **THEN** the stored events have severities 1, 2, 3 and 4 respectively, with category `news`

### Requirement: Recorded USGS payload is parsed as real data
The USGS source SHALL parse the GeoJSON `FeatureCollection` format of the USGS summary feed, taking `id` as the external id, `properties.title` as the title, `properties.url` as the link and `properties.time` (epoch milliseconds) as the UTC occurrence time.

#### Scenario: Recorded payload ingests fully
- **WHEN** ingest runs with the USGS source reading the recorded payload of 20 features
- **THEN** 20 events with source `usgs` exist, and the one with external id `us6000ueaf` has title "M 4.6 - 59 km NE of Lae, Papua New Guinea" and an occurrence time equal to epoch ms 1795941497301 in UTC

### Requirement: Live USGS fetch is opt-in
The USGS source SHALL read the recorded fixture file by default and SHALL fetch the live feed URL only when the live-fetch setting is enabled.

#### Scenario: Default run makes no network call
- **WHEN** ingest runs with default settings
- **THEN** the USGS source reads the local fixture file and no HTTP request is made

#### Scenario: Live flag switches to the feed URL
- **WHEN** the live-fetch setting is enabled and ingest runs with the HTTP call stubbed
- **THEN** the USGS source requests the configured feed URL and parses the stubbed response


#### Scenario: Live feed URL scheme is restricted
- **WHEN** the live flag is on and the feed URL is not `https` (e.g. `file:///etc/passwd` or `http://` to a non-loopback host)
- **THEN** nothing is opened and the source fails with an error; `http` is accepted only for a loopback host (a local test feed)
### Requirement: Idempotent event storage
Events SHALL be unique per `(source, external_id)`. Re-ingesting an unchanged item SHALL NOT create a new event or trigger matching again.

#### Scenario: Second ingest of the same fixtures
- **WHEN** ingest runs twice on the same fixtures
- **THEN** the event count after the second run equals the count after the first, and the second run reports 0 new events and 0 new notifications

### Requirement: Revision detection
When an ingested item matches a stored event and its severity differs, the system SHALL update the stored event and SHALL re-run alert matching for it. Updates that leave severity unchanged SHALL update the stored fields without re-running matching.

#### Scenario: Severity changes on revision
- **WHEN** a stored USGS event of magnitude 5.5 (severity 2) is ingested again with magnitude 6.1 and a later `updated` time
- **THEN** the stored event has severity 3 and alert matching runs for it

#### Scenario: Non-severity change only
- **WHEN** a stored event is ingested again with a changed title and the same severity
- **THEN** the stored title is updated and no matching runs for it

### Requirement: Source enablement
Each registered source SHALL have a persisted setting with an enabled flag, last run time and last error, created automatically when the source is first seen. Ingest SHALL skip disabled sources, including when sources are passed explicitly (e.g. by the admin "ingest now" action), and SHALL list them as skipped in the report.

#### Scenario: Disabled source is skipped
- **WHEN** the `fixture_news` source is disabled and ingest runs
- **THEN** no new news events are stored and the other enabled sources are ingested

#### Scenario: Explicitly requested disabled source is still skipped
- **WHEN** the `usgs` source is disabled and ingest is called with an explicit source list containing `usgs`
- **THEN** no USGS events are stored and the report lists `usgs` as skipped

#### Scenario: New source gets a setting
- **WHEN** ingest runs and a registered source has no persisted setting
- **THEN** a setting for it is created with enabled = true

### Requirement: Source failure isolation
A failing source SHALL NOT stop ingestion of the other sources, whether it fails when called or partway through yielding items. The failure SHALL be recorded as the source's last error and included in the ingest report; the source's last run time SHALL be updated in either case.

#### Scenario: One source raises
- **WHEN** the market source raises an error during fetch and ingest runs
- **THEN** news and disaster events are still stored, the market source's last error contains the error message, and its last run time is updated

#### Scenario: Source fails partway through its items
- **WHEN** a generator source yields one valid item and then raises an error, and ingest runs
- **THEN** the valid item is stored, the error is recorded as that source's last error, its last run time is updated, and the remaining sources are still ingested

### Requirement: Malformed item isolation
A single item that cannot be normalised or stored SHALL be skipped without stopping the other items of the same source (D-025). Skipped items SHALL be counted in the ingest report, and the source's last error SHALL state how many items were skipped and the first error, masked. A fully valid run SHALL clear the last error.

#### Scenario: One malformed item among valid ones
- **WHEN** a USGS payload contains three features and the middle one has no `title`, and ingest runs
- **THEN** the other two events are stored, the report counts 1 bad item for `usgs`, and the `usgs` last error mentions 1 skipped item

#### Scenario: Malformed item in a fixture source
- **WHEN** a fixture file contains an item with an unparseable timestamp between valid items
- **THEN** the valid items are stored and the bad one is counted, not stored

#### Scenario: Storing one item fails
- **WHEN** storing one normalised item raises a database error
- **THEN** the other items of that source are still stored and the failed one is counted as a bad item

#### Scenario: Clean run clears the error
- **WHEN** a source that had skipped items runs again with only valid items
- **THEN** its last error is empty

### Requirement: Ingest command
The system SHALL provide an `ingest` command that runs all enabled sources once (`--once`, the default) or repeatedly every N seconds (`--loop N`), followed by dispatch, and prints a report of events created, updated, notifications created and delivery outcomes.

#### Scenario: Ingest command runs the pipeline
- **WHEN** `manage.py ingest --once` runs on fixtures with matching email alerts
- **THEN** the matching notifications are `sent`, the test mail outbox holds one message per notification, and the printed report lists the counts
