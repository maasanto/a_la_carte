<p align="center">
  <img src=".github/logo.svg" alt="À la carte" width="560">
</p>

A Dokos app that lets a company pick the parts of Dokos it uses (stock, manufacturing, assets…), hide the rest, and bring them back at any time.

A service company should not have to wade through warehouses, batches and delivery notes it will never use. Switch **Stock** off and À la carte hides its fields, its dock and sidebar entries, and sets the defaults and settings that make it safe to ignore: new items are not stock items, and service orders no longer wait for a delivery. Switch it back on and everything reappears. Nothing is ever deleted.

## Installation

```
bench get-app <repository-url>
bench --site <site> install-app a_la_carte
```

Then open **À la carte** from the apps screen. It needs ERPNext (Dokos) on the `develop` branch.

## How it works

- Each feature is a YAML file in `a_la_carte/features/`: fields to hide, every link to some doctypes to hide, property defaults, settings values, dock and sidebar entries.
- Every change the app makes is logged as an **A La Carte Change**, with the value it replaced. Turning a feature back on undoes exactly those changes.
- A field an admin already customised is left alone and reported. A value an admin changed after the app set it is kept.
- After every migrate the site is brought back in line with A La Carte Settings, so a feature that is off stays off after an upgrade, and fields an upgrade adds to it get hidden too.

## Keeping features in sync with upgrades

The tests fail when a feature names a field, setting, dock entry or sidebar item that no longer exists, or hides a mandatory field without a default. Run them after every upgrade:

```
bench --site <site> run-tests --app a_la_carte
```

## License

AGPL-3.0
