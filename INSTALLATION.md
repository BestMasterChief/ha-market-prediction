# Installation and upgrades

**3.1.0b2 is a prerelease.** The default comparison mode keeps the previous headline. [Review optional requests and scoring](OVERNIGHT.md) before enabling a trial headline. The manifest requests yfinance 1.7.0. Leave the packages managed by Home Assistant in place.

## Check the existing domain first

Open **Settings → Devices & services → Market Prediction System**. The end of the integration page URL identifies the domain. Take a restorable backup of Home Assistant, its configuration, registries, custom components and any dependent secrets before making changes. Save a separate copy of the existing integration files and note your entity IDs and options. Keep backups outside the repository.

| Current entry | Path forward |
| --- | --- |
| `market_prediction` (3.0.0, 3.0.2 or 3.1.0b1) | Retain the entry and the same folder name. The 26 original unique IDs are preserved. Existing beta price guide entities also reuse their unique IDs. |
| `ha_market_predictor` (3.0.1) | This is a different domain. There is no automatic registry migration. Keep that installation intact until you can test a migration on a restored copy. |
| New installation | Install one copy under `market_prediction` and add the integration once. |

For a 3.0.1 migration, record every dashboard and automation reference on the test copy. Disable the old entry, add the restored domain on that copy and compare entity IDs before switching any references. A different domain can receive new entity IDs even when the unique ID strings are the same. Verify options, automation references and duplicate polling before deciding whether to migrate production. Avoid removing the old entry during evaluation.

## Download

Use one installation method. Source changes on main can precede a tagged release. Always verify the downloaded version and folder.

### HACS

1. Under custom repositories, add `https://github.com/BestMasterChief/ha-market-prediction` as an integration if it is not already present.
2. Enable **Pre-release** for this repository or choose **Install another version** in Marketplace. Select **3.1.0b2**. Verify the download targets `custom_components/market_prediction/manifest.json`. If a domain change warning appears, stop and check which integration is configured before removing anything.
3. Download the selected version. Keep backup copies outside `custom_components` to prevent duplicate manifests. Restart Home Assistant when safe. The source archive includes examples, which you can use separately. A HACS install leaves your existing dashboard and notifications in place.

### Manual

1. Download the desired commit or release.
2. Copy only the complete `custom_components/market_prediction` directory into the Home Assistant configuration's `custom_components` directory. Preserve the translations folder. Do not copy the repository root, virtual environments, tests or bytecode.
3. Check that `/config/custom_components/market_prediction/manifest.json` declares the domain `market_prediction`. Use the equivalent path if your configuration directory differs.
4. Restart Home Assistant when safe. Dependencies install through Home Assistant. Internet access is needed.

## Verify

1. For a new setup, use **Settings → Devices & services → Add integration → Market Prediction System**. An existing working entry should load without re-adding it.
2. Confirm version 3.1.0b2, one device and 37 entities. Compare IDs with your backup. Check status, last updated and the source symbol.
3. Inspect the three notification sensors. In an existing registry these can be `sensor.ftse_100_prediction`, `sensor.s_p_500_prediction` and `sensor.gold_futures_prediction`. New installs may include a device-name prefix.
4. Check the new state vocabulary against your automations. Prediction states now show direction or a status. Percentage estimates live on the Expected Return sensors. Closed markets no longer emit a trading direction.
5. Check a weekday refresh after 07:45 London time and confirm the forecast timestamp and session before relying on a notification. Validate closed-market behaviour separately.

For the optional card and notifications, see [Price guide and London close](PRICE_GUIDE.md). Replace the phone placeholder and check entity IDs before using the example. If you already use these templates, keep your existing configuration to avoid duplicate messages.

## Rollback

If the entry fails, IDs change unexpectedly, duplicate devices appear or schedules misbehave, stop the rollout. Restore the backed-up integration version and its original directory layout. Restore the full verified backup if the registry or related configuration changed. Check the same entity IDs and a successful update before resuming dependent automations. Never edit the entity registry by hand.
