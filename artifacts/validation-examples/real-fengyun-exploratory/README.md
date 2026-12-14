# Exploratory run on the real Fengyun samples

Input: the three real sample sets supplied by the project owner (2026-07-04, 2026-08-10, 2026-09-09; 49 original NC files), merged
into one registry directory. Window 2026-07-04 to 2026-09-09, origins every three hours, the shipped proposed decision rule.

This is an **exploratory run, not a verdict**: the rule is not frozen or approved, and three independent days cannot meet its
evidence floor (ten days). The tool answers `insufficient_evidence`, as it should.

`result.json`, the CSV files and the plots are exactly what the tool wrote. Two edits were made by hand in `report.md`: the
machine-specific paths in the recorded command line were replaced by placeholders, and the banner above the verdict was added. The
raw satellite files are not part of the repository.
