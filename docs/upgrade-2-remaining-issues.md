# Upgrade 2: remaining issues

Nothing here was hidden to make a result look better. Items marked **external** wait for input from outside this package.

## Not done or not verified

1. **Second computer.** Installation and the normal workflow were not tried on a second computer. Linux, Docker and other
   browsers were not tried either.
2. **Fengyun (stages 4 and 5).** Three real sample sets (49 files) were loaded, checked and used by plans (see
   `REAL_FENGYUN_DATA_CHECK.md`). Still open: (a) multi-day skill: three days are not enough, the proposed rule asks for ten, and
   that rule is **not frozen or approved**; (b) receipt times of the samples are unknown, availability is an assumption (creation
   plus 30 minutes); (c) positioning and map geometry are provisional until the owner verifies them; (d) the reference convention
   (15-minute or hourly observations, night hours kept or left out) differs between the owner's scripts and the validation tool and
   is not decided. The case list and API now support 2026-07-04, 2026-08-10 and 2026-09-09 at noon Seychelles time.
   Using all three dates requires the consolidated 49-sample data root, or restarting with the matching date-specific root.
   The method is experimental and not the default. **External.**
3. **Map base layer.** The default is an offline schematic frame without a coastline. The OpenStreetMap tile view is
   implemented and its arithmetic is tested, but it was **not opened in the browser pane**. Tiles need internet access, and
   the provider sees the visitor's address while tiles are on.
4. **Coordinates.** Only the Amitié coordinates appear in project sources (the research runtime and the assignments
   document). The Anse Boileau and Praslin points are approximate values read from public web pages for the locality and the
   island; they are not site or sensor positions. **External:** coordinates from the station operator and the real facility.
5. **Authorised customer facilities** do not exist yet; the map shows the category as pending external authorization.
6. **Alternative configurations.** A configuration is versioned and recorded per plan, but only the one specification file that
   the frozen research runtime reads can be calculated. A second configuration needs a change to that runtime, which belongs to the
   research package. **External decision.**
7. **Language-model answers** were tested with a simulated provider only. The model must call the knowledge tools its question
   needs, but the quality of its wording was not evaluated with a real paid model.
8. **Authorship.** The case specification and the research code record no author; the graph states "author not recorded".
   Rules written for this application carry the author and date of this package. **External:** only the research team can supply it.
9. **Identity.** Named identities need the identity file and the gateway. Without them (the local application on port 8000,
   or role access codes) records cannot be reopened after a sign-out or restart. There is no command to remove an identity or
   rotate a code (edit the file and restart the gateway), no password reset and no second factor. Request receipts are never
   purged and the data directory only grows; attached files add to it (up to 20 MB per plan).
10. **Attached files** are checked by type, signature, size and name, but are not scanned for malware. They are stored inside the
    SQLite database and are always served as downloads.
11. Running the Python tests with the default constructor can create `data/knowledge.sqlite3` and `data/fengyun.sqlite3` in
    the package data folder; both are rebuilt or empty and can be deleted.
12. The Fengyun status endpoint recomputes its report (including reading every raw file through the reader) on every request;
    with large real samples this will need caching. The registry is re-read on every request as well; the graph only notices a
    change of the registry file by its size and modification time.
13. New plans start **incomplete**: the input availability time and the facility applicability are `unverified` until an
    operator accepts them with a rationale. This is intended for a reference facility with assumed input times.
14. The gateway reads an upload body into memory before checking its size when the client does not declare it (the declared size is
    checked first); this behaviour already existed for the 64 KiB limit.

## Carried over from V3

See `V3_REMAINING_ISSUES.md` (notice-line translation on language switch, older V2 dispatch charts on narrow screens, and the
items that depend on a real site).
