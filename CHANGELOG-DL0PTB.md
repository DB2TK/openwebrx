# DL0PTB changelog

## 1.2.134+dl0ptb.2 (Update 2) — 2026-12-20

- Smart Receiver V5.5.0-alpha.1 retained unchanged.
- Replace V2.1 generic SoapyRemote modifications with the dedicated SDRplay Remote V3.0 source and feature registration.
- Keep upstream generic SoapyRemote and SDR settings controller unchanged.
- Preserve APRS compressed position symbol overlay correction.
- Add an offline migration helper and V3 smoke/migration tests.

## Git repository integration — 2026-12-21

- Integrate the three extension commits on upstream tag 1.2.134.
- Add bilingual documentation, example configuration and synthetic test fixtures.
- Point tests at the actual checkout; retain the POSIX security assertion.
- Configure Linux software/browser CI and a manual, SHA256-pinned Debian rebuild workflow.
- Validate 95 unit tests, simulated SDRplay V3, JS countdown and local DEB rebuild. GitHub software tests, browser tests and Debian rebuild passed. Physical hardware tests remain open.

## 1.2.134+dl0ptb.1 (Update 1) — superseded

- Smart Receiver V5.5.0-alpha.1 integration.
- V2.1 SDRplay additions to generic SoapyRemote (superseded by V3).
- APRS compressed position overlay correction.
