# Weather feature onboarding

The order file describes six requested model features, not observations.
Use the existing NOAA daily extract for the requested months. Each accepted
feature is billed for its numeric measurement-days at its own dollar rate.
No charge is payable for a rejected feature. One date contributes at most once
to each order; two different orders for the same date remain separate orders.

Accept an order only when the existing source supports the requested geographic
meaning and the numeric measurement covers at least the requested fraction of
calendar days. Evaluate geographic compatibility first, then measurement
coverage. Missing measurements cannot be replaced with other measurements.
Use rejection reasons `spatial_mismatch` and `insufficient_measurements`, or
`accepted`. Report the available measurement mean even for a rejected order;
use null when no numeric measurements are present. Express temperature in
degrees Celsius and precipitation in millimeters after checking the extraction
units. This review does not authorize model deployment or payment.
