# Identity, persistence, migration, retention and recovery

Scope: backend 1.4.0 with the changes of the second upgrade (named identities, configuration records, verified
restore). Every statement below is covered by an automated test unless it is marked "not tested".

## 1. Who owns a record

Every plan, adoption, review, site evidence record, acceptance and assistant conversation belongs to one **owner**.
Another owner receives 404, never the record. Where the owner comes from depends on how the application is reached.

| Access path | Owner | Same owner after sign-in again | Same owner after a restart |
|---|---|---|---|
| Gateway, **named identity** (`identity` + access code) | `gateway:user-<identity id>` | Yes | Yes |
| Gateway, role access code only (`viewer` / `editor`) | `gateway:<hash of the session cookie>` | No, every sign-in is a new owner | No |
| Local application on `127.0.0.1:8000` without the gateway | `local:<hash of an in-memory session>` | No | No |

Records of the last two rows stay in the database but nobody can reopen them. Use named identities whenever records
have to be reopened later.

## 2. Named identities

### 2.1 Set up

The identity file lists identities with a role (`viewer` or `editor`) and a salted scrypt hash of an access code.
Plain access codes are never stored. Create or extend the file with:

```text
python -m server.identities add --file identities.json --id ops-1 --role editor
```

The command prints the generated access code once. It is not stored and cannot be shown again. An identity id has 1
to 32 lowercase letters, digits, `-` or `_`; an access code has at least 16 characters. Keep the file outside the
`data` directory if backups are shared more widely than the machine itself; it holds hashes only.

Start the gateway with the file (from the `AfriCast_Product_MVP` folder, after the application itself is running on `127.0.0.1:8000`):

```text
set AFRICAST_IDENTITIES_FILE=C:\path\to\identities.json
python -m server.access
```

If the variable is set and the file is missing, unreadable, empty, contains a duplicate, an invalid id, an unknown role
or a malformed hash, the gateway refuses to start. It never starts without the identities it was told to use.

### 2.2 Signing in

The sign-in page has an optional **Identity** field. With an identity, the access code is checked against that
identity's hash and the session gets the identity's role (the role selector is ignored). Without an identity the
role access codes (`AFRICAST_VIEWER_PASSWORD`, `AFRICAST_EDITOR_PASSWORD`) work as before. When identities are
configured the role access codes are optional; any that are set must still be distinct and at least 16 characters.
API clients may post JSON `{"identity": "...", "password": "..."}` to `/access/login`.

A session lasts eight hours, ends at logout and ends when the gateway restarts. Signing in again as the same identity
reopens the same records.

### 2.3 Properties checked by tests

- A wrong code, an unknown identity, a missing code and a code of another identity are all refused with 401. An unknown
  identity is checked against a decoy hash so that the work done is the same (equal timing is not measured).
- A cookie copied before logout stops working after logout. A cookie of an identity that is no longer configured stops
  working.
- A viewer identity reads its own records and cannot write (403). An editor identity cannot read, write or accept
  anything on a plan of another identity (404).
- The existing limit of 12 sign-in attempts per minute counts every sign-in, identity or role code (by code reading; not tested for identities).

### 2.4 Rotating a code or removing an identity

The file is read when the gateway starts. To remove an identity, delete its entry and restart the gateway. To replace a
code, remove the entry, add it again with the same id and restart the gateway: the owner is derived from the id, so the
new code reopens the same records. There is no command for removal or rotation yet and no password reset or second
factor (not tested: file edited by hand).

## 3. What survives a restart

Kept in `AfriCast_Product_MVP/data/energy.sqlite3`: plans and their numerical snapshots, plan configuration records,
adopted plans and rationales, reviews, site evidence, attached files (stored with their SHA256), acceptances, assistant conversations and answers. Reports are
rendered from these records on request, so they reopen identical. Kept in
`data/request_receipts.sqlite3`: the stored responses behind `Idempotency-Key`.

Not kept: gateway and local sessions, saved personal model settings (held in memory with a time limit), the sign-in
rate-limit counters and a calculation that was running.

## 4. Migration of existing data

Nothing has to be run. When the application starts it creates the tables and the column that it needs and leaves
existing rows alone:

| Added in | Change |
|---|---|
| First V3 release | table `energy_selections`; column `energy_reviews.checks` (empty for older reviews) |
| Second upgrade | tables `energy_evidence`, `energy_acceptances`, `energy_plan_configs` |

Records created before a change stay readable: reviews without checks show no checks; a plan without a configuration
record reports `configuration: {"recorded": false}` and is checked against the current specification. Tests start the
service on databases created without each of these tables or columns.

Take a backup (section 6) before upgrading. Going back to an older release is not supported (not tested).

## 5. Retention

The application deletes nothing: there is no function that removes plans, reviews, evidence, attached files, acceptances,
conversations or request receipts, and the receipts table is never cleaned. The data directory grows with use.
How long backups are kept and when old data is removed is an organisational decision outside this software.

## 6. Backup and recovery

Run the commands in this section from the `AfriCast_Product_MVP` folder. Make a backup (the application may keep running; each SQLite file is copied with SQLite's online backup, and
writes should be paused if the two databases must match exactly):

```text
python -m server.backup --destination D:\backups\2026-11-04
```

The destination must be outside the data directory and must not exist. The backup holds every `*.sqlite3` and `*.json`
file of the data directory (attached files are inside `energy.sqlite3`) and `backup-manifest.json` with a SHA256 checksum for each file.

Restore into a **new** directory:

```text
python -m server.backup --restore D:\backups\2026-11-04 --destination D:\restore\data
```

The restore refuses to run if the destination exists and is not empty, so existing data is never overwritten. It copies
into a staging folder, checks every checksum (backups made before this upgrade have none, and the result says so) and
runs SQLite's integrity check on every database. A single failure stops it and removes the staging folder; the
destination only appears when everything passed.

To put restored data into service: stop the application, rename `AfriCast_Product_MVP/data` to `data.old`, move the
restored folder to `AfriCast_Product_MVP/data`, start the application, sign in with the same identity and open a known
plan. Keep `data.old` until that check has passed. The research data and model files are not part of the backup
(they stay at their original paths).

Covered by tests: a backup restored into a new directory reopens the plan with its adoption, reviews, evidence,
acceptances, configuration and readiness unchanged, and another owner still gets 404; a changed or missing backup file,
a corrupt database, a manifest that points outside the backup and a destination that is not empty are all refused.
A full recovery drill on a second computer is not tested.

## 7. Facility configuration records

Each new plan records the configuration it was calculated with: case identity, version, the SHA256 of the exact
specification file and its parameters, written once and never edited. A plan whose specification changed while it was
being calculated is refused. `GET /api/energy/plans/{id}` returns it as `configuration` (`matches_current` says whether
the file still has that hash). The review item `parameter_source` is checked against the recorded parameters.

`GET /api/energy/comparison?plan_a=<id>&plan_b=<id>` states whether two of the caller's plans were calculated under the
same conditions: window, load multiplier, initial and terminal charge, configuration, cost assumptions, all plan
assumptions and a complete identical 48-hour timeline. Only the forecast method may differ. Plans from before
configurations were recorded are compared through the parameters they used.

Not available: choosing another configuration when calculating. The frozen research runtime reads one fixed
specification file, so a second configuration cannot be calculated without changing that runtime. The configuration
is therefore versioned and recorded but not yet selectable.
