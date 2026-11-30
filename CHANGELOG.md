# Changelog

## [0.4.2] - 2026-11-30

### Changed

- Renamed `Edge` to `Advantage` and `Hindrance` to `Disadvantage`.

## [0.4.1] - 2026-11-29

### Changed

- When dice tie for highest, the die with the most sides supplies the base score. Every other die that rolled its maximum adds +1. A d4 and a d6 both showing 4 now score 5.

## [0.4.0] - 2026-07-25

### Added

- Added a roll distribution bar chart in the Static Checks tab.

## [0.3.0] - 2026-07-01

### Added

- Added an `Edge / Hindrance` modifier to the Static Checks tab.
- Added Attacker and Defender `Edge / Hindrance` modifiers to the Opposed Rolls tab.
- Added a bundled app icon for the desktop window and Windows taskbar.

## [0.2.0] - 2026-06-30

### Added

- Added a `Circumstance` modifier to the Static Checks tab.
- Added Attacker and Defender `Circumstance` modifiers to the Opposed Rolls tab.

### Changed

- Replaced the Opposed Rolls tie probability row with `Attacker <= Defender`.

## [0.1.1] - 2026-06-30

### Added

- Added `probability_lte` to `StaticCheckSummary`.

### Changed

- Replaced the static checks tab metric `Result >= DC` with `Result <= DC`.
- Updated static checks tab labels for clearer probability display.

### Fixed

- Fixed `QApplication` instance validation in GUI test fixtures.
