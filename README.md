<img src="assets/connectionpilot.png" alt="ConnectionPilot briefcase and arrow logo" width="96" />

# ConnectionPilot v1.1.4 — Windows

**Version: v1.1.4.** The app, Windows EXE metadata and proposed GitHub release tag share this version. A draft PR does not create a public release. This is a third-party tool and is not affiliated with or endorsed by LinkedIn.

## Important limitations

LinkedIn prohibits unauthorized automated invitations, regardless of delay or volume. Your account can be restricted or suspended. **The 500/day setting is only a local upper bound, not a LinkedIn-approved sending limit.** There is no known universally safe invitation cooldown; even longer cooldowns do not make automated sending safe. Actual sending against a live LinkedIn account is not verified and LinkedIn's changing interface may break the automation. Invitations also require recipients to accept; a request is not a confirmed connection.

## What's new in v1.1.4

### Finding relevant people

ConnectionPilot can recognize phrases across line breaks, extra spaces and hyphens. For example, “public policy” also matches “public-policy”. Each distinct term contributes 25 points, up to 100. Profile checks ignore common recommendation panels, sidebars and member posts.

For broader discovery, open **Advanced filters** and select **Check profiles with name-only or partial matches**. This is off by default because it can open more profiles. It lets a known name with no other card details, or a card with at least one relevant term below your score threshold, enter the queue for inspection. Stronger matches go first. A full profile must still meet the original score, degree and other filters before any invitation. Turning this setting on or off restarts search pagination and preserves attempt history.

### When Connect is missing

| Evidence on the verified profile | Dashboard result |
|---|---|
| First-degree badge or a Remove connection action, including in the member’s own More menu | Already connected |
| An existing Pending or Withdraw invitation control | Pending |
| Message alone, unavailable actions, or an unclear relationship | Skipped |

The app briefly checks for late-loading controls on the same page. It never selects Remove connection or Withdraw invitation. These three results use no invitation attempts. **Already connected** and **Pending** count profiles inspected in this database. They are observations from the last inspection, not a live sync of your network. First-degree results rejected during discovery are reported separately in the activity log.

A named action must match the verified member. If a dialog names another person or looks like a message composer, the app leaves the attempted invitation unconfirmed. A new status notice or the verified member’s Pending control can confirm a send. Quoted text in an article is ignored.

## Install on Windows

**Recommended:** Download the latest branded `ConnectionPilot.exe` from [GitHub Releases](https://github.com/AntnyGamer/ConnectionPilot/releases/latest). Python is not required for the standalone EXE. The program is unsigned, and Windows may display a SmartScreen warning. Third-party licenses and attributions for the packaged Windows EXE are in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt); CI includes that file with the downloadable executable.

**Run the source instead:**

1. Install Python 3.11 or newer from https://www.python.org/downloads/windows/ (enable **Add Python to PATH**).
2. Extract the ZIP. Double-click `Launch_Windows.cmd` to install any missing dependencies and open the app.
3. If you use Google sign-in: click **Sign in with Google (Chrome / Edge)**, complete LinkedIn's **Continue with Google** in the normal browser window, then close every window of that *dedicated* browser profile before clicking **Start campaign**.
4. Enter your search phrases, matching terms and optional Advanced filters. Once signed in, one click on **Start campaign** begins the sending workflow; no further connection clicks are requested.
5. Keep the program and the browser running during sending hours (8 AM–8 PM, New York time).

The source ZIP is Python source, not a compiled `.exe`. The first source-based launch requires network access to install dependencies. If Chrome or Edge is installed, the source launcher uses it instead of downloading an extra Playwright Chromium browser. The Chrome or Edge sign-in profile is kept separate from your regular browser profile. ConnectionPilot enables Chromium's browser sandbox explicitly when opening the automated browser rather than relying on Playwright's unsafe default launch setting.

## Settings

| Option | Default | Supported range |
|---|---|---|
| Campaign goal | 200 | 1–5,000 total confirmed or uncertain attempts |
| Daily invitation cap | 500 | 1–500 local attempt cap |
| Cooldown | 90 seconds | 10–21,600 seconds, including fractions |
| Sending window | 8 AM–8 PM Eastern | Fixed |
| Advanced filters | Minimum relevance score 25 | Location, role, organization, school, sector, exclusions, degree and score |

Successive search-result page requests are spaced at least 10 seconds apart within a running campaign; browser loading can make the actual interval longer.

Search phrases and relevant profile terms are **empty on a first installation**. Once a campaign has been started, its saved phrases and terms reappear when the app is relaunched; installing a newer EXE does not clear them. Use **Clear campaign data** only if you intend to erase the local invitation history, which can allow previous recipients to be approached again.

Keywords separated by commas represent alternatives (OR) within one field; active fields must all match (AND). Matching uses visible profile text, not validated LinkedIn metadata. A search may miss qualified people or include irrelevant ones. LinkedIn's built-in filters may be more accurate. The program will not invent acquaintances or emails to bypass relationship verification.

## Safety and data integrity

- Sign-in happens in a separate local Chrome/Edge profile if you select the Google option. ConnectionPilot never asks for your Google password.
- It checks that each opened profile URL and visible identity match the discovered candidate before attempting an invitation. Redirects and ambiguous identities are skipped.
- If a click may have sent an invitation but the site does not confirm, the candidate is marked **Unconfirmed**; it is not retried automatically. Uncertain attempts count toward your goal, daily cap and cooldown.
- Unconfirmed attempts are automatically set aside and the campaign continues to another person without sending a duplicate. A separate, persistent invitation-attempt record preserves the original attempt time even when a profile's status changes. The application does not convert obsolete database formats.
- The application prevents a second copy from starting against the same data folder, so two sessions cannot select and invite the same candidate simultaneously.
- The worker checks **Pause** and **Stop** again after the database write. If interrupted before dispatching the click, it releases only the new reservation and leaves that profile queued. A second pause/stop check prevents the final confirmation click if a dialog is open; the candidate stays under **Unconfirmed**. An action that was already clicked may still finish. Stop/pause does not override LinkedIn's restrictions.
- It halts on recognized verification, invitation-limit or restriction screens; it does not solve challenges. Normal invitation confirmation modals are handled automatically when their controls are unambiguous; unsupported relationship or email verification is skipped without asking you to click. This does not guarantee unattended operation if LinkedIn logs you out or presents a mandatory challenge.
- Ordinary search redirects, temporary HTTP 5xx errors, and search-page navigation timeouts defer the affected phrase **for the rest of the current run**, keep its saved page cursor for a future manually started run, and let other phrases continue. After a timeout, the app checks for a restriction notice before continuing. Redirected feed links are never treated as candidates. LinkedIn HTTP 401, 403, 429 and 999 responses stop the campaign instead of retrying blocked access.
- Each successfully loaded results page is scanned once: unreadable cards or names are reported, but do **not** automatically trigger another page visit. Discovery no longer stops at an arbitrary 15-page cutoff: previously saved page 16 cursors can continue to later results. Consecutive pages with the same set of profile links defer that phrase until a manually started run, without permanently marking the page exhausted. A page with no usable profile links also stops discovery for that phrase instead of reopening it automatically; a results page with no attached links is deferred after a single short wait. Search phrases or matching-filter changes restart pagination while retaining the invitation-attempt history.
- A previously processed profile is ignored when it reappears in another search result; queued profiles may still be rescored. Search cards are used to reject explicit first-degree connections, excluded keywords and explicit third-degree connections when a second-degree-only filter is selected. Unknown details are verified on the actual profile, not guessed.
- A navigation/inspection error before clicking does **not** trigger automatic reloading of the same profile. The candidate is safely skipped without recording an invitation, and you can explicitly requeue it later using **Retry safe skips**. This reduces redundant profile views, but does not make unattended automation acceptable to LinkedIn.
- An explicit LinkedIn restriction heading halts the campaign immediately, even on a long page. This avoids continuing after a detected restriction, but is not a guarantee that all restriction layouts will be recognized.
- The sending window, daily cap and cooldown are checked again just before the sending action, so slow page loads cannot bypass them.
- Invitations and local statuses are saved in `%USERPROFILE%\ConnectionPilot\connectionpilot.sqlite3`. Browser session profiles are inside `%USERPROFILE%\ConnectionPilot`. **Do not share the session files**.

**Data format:** The application uses its current SQLite schema directly. It does not run migration code for previous ConnectionPilot versions. Keep your local data folder if you want to retain existing settings and invitation records; unsupported older database formats are not automatically converted.

## Local checks

Run tests with:

```powershell
py -3 -m unittest discover -s tests -v
```

Tests use simulated LinkedIn pages, not an authenticated LinkedIn account. A passing local test suite is not proof that current LinkedIn live invitation sending works.

## Unattended invitation handling

- The program handles clearly identified **Send without a note**, **Send invitation**, contextual **Send now**, **Send request**, and **Send** confirmation buttons on its own.
- If LinkedIn asks for relationship or private-email proof that the program cannot truthfully supply, that candidate is skipped automatically. It never invents relationship details or email addresses.
- If an invitation might have been initiated but cannot be confirmed, the candidate is marked **Unconfirmed**, never automatically retried, and the campaign continues to another candidate. This is a safety tradeoff; it may mean fewer confirmed invitations than requested.
- The app stops on sign-in expiration, account limits, security/verification challenges, or explicit Stop. Such service-side requirements cannot be guaranteed away; it is not possible to promise 100% successful unattended invitations.

## Reliability fixes in this v1 build
- A pre-click profile inspection failure is skipped without automatically reloading the same member. **Retry safe skips** permits deliberate reinspection, while potentially sent invitations are never automatically retried.
- Stalled discovery stops without automatic retry cycles. Failed search phrases are deferred for the remainder of the run instead of repeatedly reopening the same page.
- The last invitation attempt is selected by offset-aware chronological time, so clock fall-back and imported records cannot pick an older invitation.
- A session that redirects to LinkedIn login/authwall is now recognized as a halt condition rather than continuing through other profiles.

## Additional deep-review reliability corrections

- When search phrases are removed or replaced, the program discards **unattempted queued and filtered** leads from previous searches, then restarts discovery under the new phrases. Reordering searches or adding new searches does not discard existing leads. Recorded invitations, uncertain outcomes and other history remain intact. An old lead can still appear again if it matches the new searches.
- The campaign goal uses the **total number of recorded Connect attempts**, including attempts later marked skipped because LinkedIn requested verification. They are also counted toward the daily cap and cooldown. This is deliberately conservative: an attempted click is not a confirmed delivery, and a campaign may stop before the requested number of confirmed invitations.
- The dashboard shows total recorded attempts so this conservative goal is understandable.
- All settings validation uses explicit error handling, even when Python is launched with optimizations enabled.

### Further v1 reliability fixes

- The launcher resolves dependency and program paths from its own folder, even if started from a different working directory.
- When a candidate appears in more than one search, a stronger match updates the queued candidate's score and summary without changing their name, attempt state, or original discovery time.
- If Pause arrives while a search-results page is already being inspected, the app finishes reading that loaded page and advances its saved cursor before pausing. It does not open the next page until Resume, avoiding a duplicate page navigation; Pause can take slightly longer to take effect during local card inspection.

Additional checks in this v1 build:

- A delayed invitation-confirmation dialog will not be submitted after the configured sending window closes or the daily attempt cap is exceeded. The earlier Connect action remains in the attempt ledger to avoid duplicate retries.
- Malformed or out-of-range saved goal/cap values recover to documented defaults on startup, without changing valid saved values.
- Search results containing only generic action links are not treated as identified people. The app does not revisit those results automatically just to resolve unreadable names; this may miss candidates but avoids additional LinkedIn requests.

These corrections do **not** establish live-site compatibility or create an approved invitation rate.

## Privacy, security, and GitHub source

Read [SECURITY.md](SECURITY.md) before using or publishing the program. The
program does **not** disguise automation; it is not LinkedIn-approved, and no
cooldown makes it compliant with LinkedIn's User Agreement. The only dependable
way to avoid automation-related account restrictions is not to use unauthorized
automation. Choosing a private GitHub repository helps avoid accidental public
source publication; it does not reduce LinkedIn's account or legal rules.

The application uses an exact LinkedIn HTTPS-origin check and fails closed if
a page unexpectedly redirects off-site. Errors saved in local diagnostic logs
are shortened and redact URLs and obvious credential fields. Dependencies are
pinned for reproducible installation; update them after security review.

Your login session, cookies and contact history live **outside the source
folder**, under `%USERPROFILE%\ConnectionPilot`. Never upload or share that
folder. `.gitignore` and `scripts/prepublish_check.py` provide extra checks
against accidental publication, but they cannot prevent someone from
intentionally copying secrets. An automated GitHub workflow runs offline
simulations on each source change; it never signs into LinkedIn.

The source is hosted in the **public** `AntnyGamer/ConnectionPilot` GitHub repository.
Never commit the local browser profile or SQLite database.

## CI reliability and GitHub protections

Run `python scripts/run_tests.py` for isolated, timeout-bounded test suites. A
process that prints `OK` but fails to exit is reported as a failure. GitHub
Actions runs the same runner with a job timeout. Dependabot and CodeQL
workflows supply automated dependency and source scanning; GitHub-hosted
results must be checked before requiring their statuses.

See [GitHub repository protection setup](.github/PROTECTIONS.md) for the
**manual GitHub Settings** steps needed to actually enforce protection on
`main`, and enable secret scanning and Dependabot alerts.

## Dependency versions

- `playwright==1.66.1` — pinned Python Playwright runtime version.
- `tzdata==2026.6` — latest published Python time zone data, released October 28, 2026.
- GitHub Actions `actions/checkout@v7` and `actions/setup-python@v7` — current major versions.
- `github/codeql-action@v4` — latest supported major version.

The Windows launcher reads the pins directly from `requirements.txt` so
Dependabot updates remain in sync with runtime installation. The Windows-only
PyInstaller build dependency is separately pinned in `requirements-build.txt`
so Dependabot can also monitor its updates. If the matching Chromium build is
missing, the source launcher uses installed Chrome or Edge when available.
Otherwise, it downloads the matching Chromium build.
Release checks are performed with offline tests; signed-in LinkedIn behavior
requires separate real-world verification.

## Branding and Windows executable

The official **briefcase-and-arrow** logo is shared by the README, the desktop
header/window, the Windows taskbar, the branded executable, and future releases.
The transparent 256×256 `assets/connectionpilot.png` is the main icon; the
multi-resolution `assets/connectionpilot.ico` supplies the Windows icon.
For small Windows taskbar icons, the ICO contains custom simplified 16, 20,
24, 32, 40, and 48px frames (plus 64, 128, and 256px frames). The app loads
`assets/connectionpilot-header.png` at its native 48px size instead of using
Tkinter's pixel-skipping resize, and applies the Windows ICO after the PNG so
it cannot be overwritten by a lower-resolution scaled taskbar image.

To regenerate the size-optimized ICO and header PNG from the approved primary
logo, install Pillow for development only (`python -m pip install Pillow`)
and run `python scripts/build_icons.py`. Pillow is not required to run the
application or its normal test suite.

If Windows still shows the previous blurred icon immediately after updating,
unpin the old shortcut and pin the new `ConnectionPilot.exe`. Windows caches
icons for existing taskbar pins; an old pin may retain an earlier image. The
1280×640 `assets/social-preview.png` is the matching repository preview.
GitHub's repository social preview must be uploaded separately in
**Settings → General → Social preview**; committing the file does not change
that GitHub setting.
The displayed version is **v1.1.4**.
When that version's release tag already exists, a later successful main-branch build leaves the immutable published release untouched; the fresh compiled EXE is still available as a GitHub Actions build artifact. Publishing a new release requires intentionally updating the version and tag.

The repo also contains a **Windows-only** GitHub Actions build at
[Actions](https://github.com/AntnyGamer/ConnectionPilot/actions/workflows/windows-build.yml)
that packages a `ConnectionPilot.exe` (Python not required on the user's PC),
embeds the icon and version metadata, and tests the actual executable's
startup, bundled resources, timezone data, local SQLite storage and offline
Chrome/Edge launch from a clean profile before publishing the build artifact. Download
`ConnectionPilot-v1.1.4-Windows-EXE` from the successful workflow's Artifacts.
This is an unsigned executable and Windows SmartScreen may warn; no code
signing certificate is bundled. The executable uses Chrome/Edge for Google
sign-in and needs the relevant browser available on your PC.

The normal ZIP with `Launch_Windows.cmd` is still supported for users
who prefer running Python source. The `.exe` build is generated on Windows
CI rather than cross-compiled on Linux; a successful hosted build must be
confirmed before claiming a tested executable download exists.

The Windows EXE includes the complete pinned IANA timezone rules (`tzdata`)
as **compressed application data**, without bundling unnecessary package source
or metadata. This supports historical daylight-saving changes and a portable
Eastern-time schedule even on Windows computers without system IANA data.

## Automatic GitHub Releases

After a successful Windows build on a commit merged to `main`, GitHub Actions
publishes the verified `ConnectionPilot.exe`, its SHA-256 checksum, and the matching PNG and ICO logo assets on the
[latest GitHub release](https://github.com/AntnyGamer/ConnectionPilot/releases/latest).
After the v1.1.4 code is merged into `main` and its verified Windows build succeeds, the workflow publishes **v1.1.4**. Until then, the latest public release may still be an earlier version.
The future release tag is `v1.1.4`, bound to the verified source commit on `main`. PR builds do not publish this tag.
The workflow refuses to replace an existing release with a different binary. Pull request builds run checks and produce test artifacts but
**never** publish a public release. Publishing uses a write-scoped token only
after a successful Windows test/build job.

A standalone EXE does not contain Playwright's separately distributed Chromium.
If that browser is absent on the user's machine, the program falls back to
installed Chrome or Edge and reuses its dedicated sign-in profile. For Google
sign-in, click the existing sign-in button first and complete authentication
in the regular browser window. This does not circumvent service restrictions.
