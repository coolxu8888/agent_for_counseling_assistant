# 登录页视觉与交互验收

Date: 2026-10-21

final result: passed

## Scope and source of truth

只替换现有工作台的登录界面，不迁移框架，不修改 DeepSeek、Token 记录、聊天、Word、OCR 或个案业务接口，不部署线上。

- Source visual truth: `C:/Users/win/Documents/Codex/2026-05-15/agent/docs/evidence/design/login-approved-reference.png`
- Implementation: `http://127.0.0.1:56796/`
- Implementation screenshot: `C:/tmp/agent-login-qa/login-desktop.jpg`
- Browser: Codex in-app browser, controlled through CUA and its documented browser APIs; no external-browser fallback
- State: unauthenticated, Chinese, empty inputs, remember-account unchecked, no open modal
- Reference: 1487 × 1058 physical pixels
- Render: 1487 × 1058 physical pixels, 1487 × 1058 CSS viewport, device scale factor approximately 1
- Asset: 1486 × 1058; aspect ratio preserved. One-pixel output-size discrepancy is not treated as a content/layout regression.

## Full-view and focused comparison evidence

The reference and latest desktop screenshot were both opened with `view_image`, then assembled into deterministic contact sheets and inspected together, not judged solely from separate screenshots.

- Full comparison, original on the left: `C:/tmp/agent-login-qa/comparison-full.png` (2974 × 1058)
- Focused form comparison: `C:/tmp/agent-login-qa/comparison-form.png` (700 × 450; the same 350 × 450 crop from both images)
- Mobile: `C:/tmp/agent-login-qa/login-mobile.jpg` (390 × 844)
- Windowed: `C:/tmp/agent-login-qa/login-windowed.jpg` (912 × 684)
- Laptop: `C:/tmp/agent-login-qa/login-laptop.jpg` (1280 × 720)
- Short mobile viewport: 320 × 568; content scrolls vertically, the footer dialog remains reachable, no horizontal overflow
- Default in-app viewport restored after QA (912 × 676); preview left open

## Required fidelity surfaces

| Surface | Reference and final rendered evidence | Result |
| --- | --- | --- |
| Typography | Regular-weight Chinese welcome heading, navy subtitle; final heading approximately 36px / 43.2px, weight 400, system Chinese sans-serif. Raster font antialiasing is not claimed identical. | Passed |
| Spacing/layout | Desktop form x=89.2, top=230.2, width=304.1; account input y=367.4 and 48px high; login button y=595.4 and 50px high. No centered white card. | Passed |
| Colors/tokens | Login-specific navy `#07516a`, ocean/cream illustration, teal button `#00536b`, transparent form background, 4px field/button radii. Workbench palette is unchanged. | Passed |
| Image quality | Supplied bridge perspective, group, colored walking person, dawn sun and mist composition remain. Only raster UI was inpainted out using the built-in image tool. No substitute SVG/div illustration and no stretching. | Passed |
| Copy/content | Heading, subtitle, account/password fields, remember control, login and footer labels follow the source; the forgotten-password question mark is omitted following the user's concise-copy preference. | Passed with declared punctuation variation |
| Icons/controls | Thin outlined account, lock, eye and close icons use the existing Lucide family. Native inputs, checkbox, buttons and dialog—not a static image made to look interactive. | Passed |
| Responsive behavior | Wide desktops preserve the whole art at the right rather than cropping the crowd behind the form. Windowed layouts use a right-side illustration; phones use form above illustration. | Passed |

## Comparison history and repairs

1. [P1] Previous product login was a centered generic white card with old copy and no approved artwork. Replaced it with the supplied illustration and a transparent left-side live form. Post-fix: full-view comparison and desktop screenshot.
2. [P2] At the default narrow in-app window, minimum readable control sizes overlapped crowd figures. Changed windowed composition to a right-side illustration; changed mobile to a flow layout instead of absolute overlap. Post-fix: windowed/mobile screenshots and measured horizontal widths.
3. [P2] Inherited workbench styles made the account label/icon gray, and the heading was too heavy/low. Scoped login colors, matched regular heading weight, removed negative letter spacing, and lifted heading/subtitle by 7px without moving the correctly aligned fields. Post-fix: focused form comparison.
4. [P2] At 1280 × 720, `object-fit: cover` cropped the illustration and put the login button over a crowd member. Changed desktop artwork to proportional containment/right alignment, and adjusted compact-height form placement. Post-fix: `login-laptop.jpg`; full person silhouettes, complete sun, and clear footer.
5. [P2] A later shared entry-transition selector overrode button scale/color transitions. Restored explicit opacity, translate, color, shadow and scale transitions on the login button; secondary controls also have press/hover feedback. Post-fix computed properties: `opacity, translate, background-color, box-shadow, scale`, durations `0.28s, 0.44s, 0.18s, 0.18s, 0.18s`.

No actionable P0/P1/P2 visual findings remain in the tested viewports. The implementation was faithfully compared against the selected design, including the full illustration and focused form, rather than passed from functional tests alone.

## Browser checks and interaction loop

| Check | Evidence | Result |
| --- | --- | --- |
| Identity | URL is the requested local service; title `Counselor Assistant` | Passed |
| Meaningful screen | Chinese welcome heading, labeled inputs, login button and illustration rendered | Passed |
| No error overlay | Screenshots and rendered DOM have no framework error surface | Passed |
| Console | In-app browser error/warning logs empty | Passed |
| Password eye | Hidden → visible → hidden, value unchanged | Passed |
| Login/logout | Synthetic credentials → workbench → logout returns to new login, password cleared | Passed |
| Remember account | Checkbox governs account-name-only persistence; no password or server-session lifetime stored by this feature | Passed (unit and browser control checks) |
| Secondary controls | Forgot-password, privacy, Cookie and ICP controls open real dialogs; close and Escape work | Passed |
| Language | English heading shown, then restored to Chinese | Passed |
| Accessibility | Explicit labels, aria-live status, icon button names, modal focus behavior; underlying main is inert while login is active | Passed |
| Reduced motion | Emulated `prefers-reduced-motion: reduce` produces 0s button transitions, then emulation restored | Passed |

The flow tested was: local entry → new login → password visibility/remember option → synthetic authentication → existing workbench → logout → new login.

## Automated checks

- New test-first login tests: 3 passed (first entry, password visibility, account-only remembering)
- Existing frontend DOM/continuation/OCR/race-contract checks: passed
- Document editor tests: passed
- JavaScript syntax check: passed
- `git diff --check`: passed (existing Windows LF/CRLF notices are not whitespace failures)
- Python suite: **649 tests passed**, 247.033 seconds; full output `C:/tmp/agent-login-qa/python-tests-final.log`
- Initial HTTP test failures were caused by local requests entering Privoxy; setting process-local `NO_PROXY=127.0.0.1,localhost` resolved them without changing product code or machine proxy settings.
- One legacy test expected the old heading string; updated it to check the login's accessible heading relationship instead. Full suite rerun passed afterward.

## Intentional variations and release limits

- Preserve the existing Chinese/English switch as discreet top-right text controls; it is not present in the raster mock.
- Mobile/windowed arrangements are responsive extensions, not separate approved reference images.
- Inpainting preserves the illustration's composition but does not guarantee pixel-identical brush texture. HTML button fill is solid rather than a baked raster-paint texture.
- Remember me remembers the account name only, not the password, and does not extend server-session validity.
- Self-service password recovery is not implemented. Its dialog states this plainly. Privacy/ICP dialogs explicitly state that formal information is not yet published/configured; no fictional legal text or registration number was created.
- Signup-enabled layout, other browser engines, physical phones and live DeepSeek calls are not covered by this login-only pass.
- Local service uses isolated synthetic data. This is not a deployment or production-release acceptance.

## Implementation checklist

- [x] Keep existing native app and unrelated dirty changes intact
- [x] Save approved reference and cleaned production image in the repository
- [x] Use real controls and preserve existing authentication API
- [x] Make the login the default first screen; older introduction remains opt-in via `?intro=1`
- [x] Compare full native-size view and focused form together
- [x] Fix overlap, typography, icon color and laptop cropping
- [x] Verify desktop, windowed and mobile views and primary interactions
- [x] Restore browser viewport and reduced-motion emulation; leave preview open
