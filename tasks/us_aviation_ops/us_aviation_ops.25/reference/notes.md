# NOAA LCD extraction notes

The NOAA LCD documentation PDF was read directly. The `Visibility` definition is on PDF page 5; `Precip Total` and the hourly precipitation-table trace convention are on page 6; and the special-indicator definitions (`s`, `M`, and blank) are on page 7. The gold PDF extraction table records these five source-backed rows and their page references.

The evidence table is the 877-row subset of 2024 observations whose visibility is nonblank and fails a direct numeric cast. It preserves the raw visibility string, the raw precipitation field, the event classification, and both relevant documentation page references.
