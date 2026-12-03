# 2026-12-03 MIS date-basis incident
Research/maintenance only; trading authority 0. Independently compared each saved MIS row's units and unit_delta with exact-date PCF history and its preceding trading date. Select max coverage, then latest observation. Neither source is automatically ground truth; retain original values. No relabeling.
| MIS report date | comparable | previous only | same only | both | neither |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2026-11-26 |19|14|3|2|0|
| 2026-11-27 |19|9|3|7|0|
| 2026-11-30 |19|12|3|4|0|
| 2026-12-01 |19|12|3|4|0|
| 2026-12-03 |16|12|2|2|0|
| total |92|59|14|19|0|
11/24, 11/25, 12/02 no usable MIS observation in checked history. 12/03 three missing PCF comparisons. This is an internal archive cross-check, not an independent fetch of original MIS or issuer payloads.
Policy: MIS DATE_BASIS_HOLD, no current-day net flow, directional weather, AEP, or fallback use. Do not move all records one day. Original records retained for audit; UI suppresses MIS amounts and ranks. PCF history, timely locks and AEP formulas unchanged. No T86 publication; PR22 remains HOLD pending explicit permission and stable source. TDCC 11452, SITCA 11109 and authorized matching-date quotes are candidates for separate validation only.
Reactivation requires original source field/business-date confirmation, exact issuer cross-check over predeclared 10–20 trading days, scope/date/corporate-action and rights review, explicit approval. Even full same-day match in one batch does not release HOLD.
