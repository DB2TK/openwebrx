# DL0PTB extensions for OpenWebRX+

[Deutsch](README-DL0PTB-DE.md) | [DL0PTB changelog](CHANGELOG-DL0PTB.md) | [Upstream README](README.md)

Development fork by DB2TK for the DL0PTB amateur radio WebSDR. This is an independent integration, not an official OpenWebRX+ release.

- Upstream: [luarvique/openwebrx](https://github.com/luarvique/openwebrx), 1.2.134, commit `ec5b4d81294b662042ed003da5d9eb6e9da0952f`
- Integration: **1.2.134+dl0ptb.2** (Update 2)
- Smart Receiver: **V5.5.0-alpha.1**
- SDRplay Remote: **V3.0**

The `master` branch is reserved for upstream; `dl0ptb` integrates the extensions as separate commits. The original source and copyright notices are retained under the upstream [AGPLv3 license](LICENSE.txt).

## What's included

- **Smart Receiver:** band/category and native profile mapping, server-side protection of active receivers, optional profile ownership and inactivity timeout, status feedback and native admin interface. The actual selection and switch policy is enforced on the server, not just in the browser.
- **SDRplay Remote V3:** dedicated `sdrplay_remote` source registered with the feature detector, forced remote driver selection, device/profile options for gain, AGC, Bias-T, notch and IQ correction, and native SDRplay sample-rate validation. The generic `soapy_remote` source remains upstream. A compatible connector, SoapyRemote server and SDRplay driver are still required; hardware limits and the modified driver required for IF gain reduction must be validated on the deployment.
- **APRS compressed overlay:** decoding correction for compressed position packets with symbol overlay and coordinate validation.

OnAir SDR, Antenna Manager, Device Status, Toolbox and separate plugins/services are not bundled in this integration.

## Configuration and migration

Keep all real station configuration, credentials, private addresses and backups outside this public repository.

For an existing installation, preserve the current Smart Receiver configuration and plugin loaders. For a fresh isolated installation only, `examples/smart_receiver-v55.json` is an empty protected-mode starting point. Place it in the OpenWebRX data directory (normally `/var/lib/openwebrx`) only if no earlier configuration exists; use the service owner and mode 0600. Configure categories, bands and native profiles under `/settings/smartreceiver`. Merge the line from `examples/init.js.fragment` into the existing receiver plugin loader; do not overwrite it.

Existing generic SDRplay Remote devices using V2.1 options must be migrated to `sdrplay_remote`; existing V3 devices do not need a type migration. Review a private offline copy first:

```bash
python3 tools/migrate_settings_v3.py /path/to/private/settings.json
python3 tools/migrate_settings_v3.py /path/to/private/settings.json /path/to/private/settings-v3.json
```

The migration preserves IDs and profiles and refuses ambiguous device/profile selectors. It never writes over the input. Back up the real configuration and keep a rollback package; do not combine incompatible V2.1/V3 types when rolling back.

## Tests

Use Python 3.11 on Linux and Node.js. The tests execute current checkout sources, not a second application tree. Python unit test modules must run in separate processes because native dependencies are mocked.

```bash
for test in test_guard.py test_ownership.py test_aprs_overlay.py test_configuration.py test_migration_v3.py; do
  python3 -m unittest discover -s tests -p "$test" || exit 1
done
PYTHONPATH="$PWD" python3 tests/test_sdrplay_remote_v3.py --simulate-csdr
node tests/test_countdown.js
```

The SDRplay smoke test simulates CSDR; it does not start physical SDR hardware or an HTTP server. The configuration suite expects Linux POSIX mode 0600: Windows cannot establish the same chmod semantics. On recent Python versions setuptools can provide the removed distutils module; test the target Debian version as well.

For browser fixtures (isolated simulated server):

```bash
python3 -m pip install playwright==1.51.0
python3 -m playwright install --with-deps chromium
for test in test_browser.py test_accessibility_browser.py test_admin_browser.py; do
  python3 "tests/$test" || exit 1
done
```

The browser tests use the Playwright-managed Chromium. GitHub Actions separates software and browser jobs; no hardware is accessed. The software and Chromium browser workflows passed on GitHub Actions.

## Rebuild the Update 2 Debian package

The version-specific helper recreates the integration from the exact upstream DEB, overlaying only verified sources from this Git checkout. It is not a general packaging tool for later releases and does not install or stop services.

```bash
python3 tools/build_dl0ptb_deb.py /path/to/openwebrx_1.2.134_all.deb ./openwebrx_1.2.134+dl0ptb.2_all.deb
```

Required upstream DEB SHA256: `e6ed781efb2b3ec58d2012ada88b89453e2b06a6014f9d5ebfb58529828b5676`.

The helper verifies the original DEB and manifest, checks unchanged packaged program files, builds a new DEB and verifies the extracted modified files. Package metadata can make the final package checksum differ from earlier builds. Run only on Linux, outside the live installation. The manual GitHub Actions rebuild workflow requires an HTTPS URL for that exact public upstream DEB, verifies the hash and makes a downloadable build artifact; it does not create a release. The Debian rebuild workflow has successfully completed on GitHub Actions. Manual dispatch requires the workflow on the fork’s default branch; setting `dl0ptb` as default preserves the upstream `master` branch.

**Validation status:** 95 Python unit tests, simulated SDRplay V3 smoke test, JS countdown test and local DEB rebuild passed on Linux against the integrated source. GitHub Actions software tests, Chromium browser tests and the Debian rebuild passed. Physical hardware and fresh deployment tests remain open.
