# Changelog

All notable changes to ACAN Studio are documented here. The project follows a
lightweight versioning scheme: patch releases fix regressions, minor releases
add creator-facing capabilities, and major releases may change workflows.

## [Unreleased]

Further changes after 1.3.5 will be recorded here.

## [1.3.5] — 2026-10-29

### Fixed

- Remove the MangoTV `mgtv_purview` match filter because current yt-dlp exits
  successfully and silently when that extractor-specific field rejects a
  video, leaving no file and no useful error.
- Keep authenticated downloads on the single logged-in attempt, log the
  reported purview value for diagnosis, and rely on the existing media-duration
  verification to quarantine 2/5-minute preview files instead of blocking
  valid full streams before download.
- Make macOS packaging check for the installed speech-recognition module without
  importing the full runtime, avoiding an unnecessary build-time stall.

## [1.3.4] — 2026-10-13

### Fixed

- Replace the unsupported parenthesized MangoTV match-filter expression from
  1.3.3 with the valid `mgtv_purview = 200` access check.
- Keep blocking anonymous preview streams while allowing authenticated accounts
  whose MangoTV response grants full playback access.

## [1.3.3] — 2026-10-12

### Fixed

- Combine MangoTV access checks into one all-conditions filter so an anonymous
  2/5-minute preview cannot pass when the stream reports `mgtv_purview=101`.
- Never fall back from a failed authenticated MangoTV request to an anonymous
  preview request.
- Stop before downloading when the selected browser Cookie database is blocked
  by macOS, with direct guidance for Full Disk Access or Cookies.txt import.

## [1.3.2] — 2026-09-16

### Fixed

- Detect when macOS privacy controls block access to Chrome or Edge cookie
  databases instead of reporting that the browser merely has no cookies.
- Add targeted Chinese recovery guidance for Douyin cookie retries and a
  settings shortcut to macOS Full Disk Access.
- Recognize both legacy `Cookies` and Chromium `Network/Cookies` locations.
- Keep Intel packaging working on Apple Silicon hosts whose current Xcode
  command-line tools contain arm64-only Swift and Mach-O helper components.

## [1.3.1] — 2026-09-08

### Fixed

- Keep MangoTV's initial metadata request compatible with the public web player
  so valid videos are not incorrectly rejected as geo-blocked.
- Preserve the logged-in browser device identity for the stream request and add
  a specific Chinese message for genuine region or copyright restrictions.

## [1.3.0] — 2026-09-08

### Added

- Add an MP3-to-WAV action that writes broadly compatible 16-bit PCM audio,
  preserves the source sample rate and channel layout, and avoids overwriting
  existing files in the Audio library.

## [1.2.1] — 2026-09-07

### Fixed

- Include and explicitly load CA certificates for HTTPS short-link resolution
  and Weibo link checks in frozen apps; keep certificate and hostname checks enabled.
- Recognize Douyin's exact `Fresh cookies (not necessarily logged in)` failure.
  Explain that HTTP 403 may persist even with browser cookies and is not proof of missing login.
- Log the running app version and loaded CA count; add `--check-https URL` for
  diagnosing packaged HTTPS without opening a window.

### Known limitations

- The reported Douyin video still returns HTTP 403 with the current bundled
  yt-dlp and Chrome cookies. This release fixes link resolution, not that platform refusal.

## [1.2.0] — 2026-08-31

### Added

- Dependency-light `acan_studio.core` modules for URL and content detection,
  media formatting, SRT conversion, download command construction, and failure
  suggestions.
- A first automated core test suite and GitHub Actions workflow.
- `CONTRIBUTING.md`, issue templates, a pull request template, and
  `ROADMAP.md`.

### Changed

- The desktop application now delegates pure media and downloader logic to
  the reusable core modules while keeping the existing GUI workflow.
- Project version is centralized in `VERSION` and packaging scripts default to
  1.2.0.

### Fixed

- Douyin and Weibo download attempts no longer read Chrome cookies unless a
  cookie source is explicitly enabled in Settings.
- Pasted URLs have surrounding share-text punctuation removed.
- SRT timestamps correctly carry rounded milliseconds into the next second.

## [1.1.8] — 2026-08-29

- Improved YouTube JavaScript challenge support with bundled Deno and EJS
  components in the compatibility build.
- Added resilient YouTube transport fallbacks and Apple Silicon/Intel macOS
  compatibility packaging.

[Unreleased]: https://github.com/fanxiaoyu7220/ACAN-Studio/compare/v1.3.5...HEAD
[1.3.5]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.5
[1.3.4]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.4
[1.3.3]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.3
[1.3.2]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.2
[1.3.1]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.1
[1.3.0]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.3.0
[1.2.1]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.2.1
[1.2.0]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.2.0
[1.1.8]: https://github.com/fanxiaoyu7220/ACAN-Studio/releases/tag/v1.1.8
