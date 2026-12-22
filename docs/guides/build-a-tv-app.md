---
title: Build an Our Days TV app for another brand
summary: Self-contained guide for building, securing, installing and testing an Our Days TV launcher for Android TV / Google TV, LG webOS, Fire TV and other TV platforms.
type: reference
audience: [developer, agent]
sources: [album/dist/tv.html, album/dist/tv.js, album/dist/tv.css, tv/index.html, tv/launch.js, tv/launch.css, tv/config.xml, scripts/stage-tv.py, docs/TV-platforms.md, docs/TV-testing.md]
verified: 948f793
---

# Build an Our Days TV app for another brand

Give this single page to a developer or coding assistant to build an Our Days TV app for a television or streaming box other than Samsung Tizen. Every contract, security rule, manifest, build file and test step needed to build a launcher without consulting other repository files is included here.

> [!NOTE]
> **Testing status:** Our Days has been tested on **one Samsung TV running Tizen 10.0** ([tv/README.md](../../tv/README.md)). The Android TV / Google TV, LG webOS, Fire TV and other-brand instructions below are checked against each vendor's current documentation, but **have not yet been tested on physical hardware**. Test against a disposable fictional album first and record real-device results before recommending a build to a family.

## 1. What the TV app must do

The TV app is a **read-only**, remote-controlled viewer for the family's home album on their local network. It never edits, deletes, uploads, signs in or caches family photos on the TV.

### Screens and zones

1. **Launcher screens** (before `/tv.html` loads):
   - **Setup view** (first run or when changing address): prompts once for the home album origin (e.g. `https://photos.example.org`), validates it with Section 3, and saves it locally. When editing an existing saved address, also offers **Forget saved address** and **Cancel**.
   - **Loading view:** displays `"Opening the album…"` on a dark high-contrast background (`#0f1714` background, `#f5f2eb` text, 10-foot readable sizes ≥ 28 px body / ≥ 44 px heading, ≥ 5% overscan safe margin) with an 8-second timeout.
   - **Offline / error view:** displays `"The album is not reachable"` (or a certificate error message when the platform exposes TLS errors) with focusable controls: **Retry** (focused by default), **Change album address**, and **Exit**.
2. **Browse screen** (served by `<origin>/tv.html`), three vertical zones:
   - **Filter row** (top): `↻ Refresh`, `All events`, `Trips`, `Everyone`, one button per family member, and the match-mode toggle (`Any selected` / `Only together`).
   - **Year row** (middle): `★ Surprise me`, `All years`, then one button per non-empty year (newest first).
   - **Event grid** (bottom): 4:3 event cards with face-aware crop (`object-position`), photo count badge, title, date range and place.
   - **Status line** and **key hint bar**: display current period, event/photo counts, active people filter, empty-result help (`"No matching events. Try another year or choose Everyone."`), or load errors (`"Could not load the album. Check the home server and press OK on the year to retry."`).
3. **Slideshow screen** (full-screen overlay):
   - Plays from the selected event forward through subsequent visible events.
   - Event title card (title, date range, place) for 3.5 seconds at the start of each event; first photo stays 7.5 seconds, subsequent photos 6 seconds each.
   - Cross-fade between two image layers, preloading one slide ahead; failed images skip cleanly.
   - Bottom caption (`title · date` and `n / total`), linear progress bar, and `"Paused · press OK to continue"` indicator when paused.
   - Stops and returns focus to the last viewed event card after the final photo.

### Remote keys in every place

`album/dist/tv.js` listens on `document` for `keydown` and maps standard DOM `key` and `keyCode` values:

| Logical action | Recognised DOM `key` / `keyCode` on `document` | Launcher (setup / offline) | Browse: filter row | Browse: year row | Browse: event grid | Empty / load error | Slideshow |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Left** | `ArrowLeft` / `37` | Move between controls | Previous filter button | Previous year/control (loads year after 250 ms) | Previous card in row | Nothing | Previous photo (or previous event's last photo) |
| **Right** | `ArrowRight` / `39` | Move between controls | Next filter button | Next year/control (loads year after 250 ms) | Next card in row | Nothing | Next photo (or next event with title card) |
| **Up** | `ArrowUp` / `38` | Move up | Nothing | Move to filter row | Up one row; top row moves to year row | Nothing | Nothing |
| **Down** | `ArrowDown` / `40` | Move down (on loading screen, can open Setup) | Move to year row | Move to event grid (if non-empty) | Down one row (last partial row snaps to last card) | Nothing | Nothing |
| **OK** | `Enter` (`13`), Space (`32`) | Activate focused button (default: Retry / Save) | Apply filter / refresh | On `★ Surprise me`: start random slideshow; on load error: retry year; otherwise enter grid (or filters if empty) | Start slideshow from focused event | Retry `start()` | Toggle pause / continue |
| **Back** | `10009` (Samsung), `461` (LG webOS), `XF86Back`, `Escape` (`27`), `Backspace` (`8`) | Cancel setup (if editing) or exit app. **Never** intercept `Backspace` while a text `<input>` is focused! | Move to year row | Exit app (on Samsung via `tizen`; see platform chapters for other TVs) | Move to year row | Exit app | Stop slideshow and return to focused event card |
| **Play / Pause** | `MediaPlayPause`, `10252`, `415`, `19` | Nothing | Nothing | Nothing | Nothing | Nothing | Toggle pause / continue |
| **Rewind / Fast forward** | `MediaRewind` (`412`), `MediaFastForward` (`417`) | Nothing | Nothing | Nothing | Nothing | Nothing | In a playing video: 10 seconds back or forward |

In the slideshow, **OK** or **Play / Pause** on the picture of a video plays it. While it plays, **Left** and **Right** move 10 seconds and **Back** returns to its picture. A wrapper must allow the page to play sound, and should pass the rewind and fast-forward keys on.

Pointer, mouse and touch also work on `/tv.html`: clicking any filter, year or event card acts like OK; in the slideshow, clicking the left 25% steps back, right 25% steps forward, and middle 50% pauses or resumes.

### Filters, series, wake and visibility rules

- **Trips** switches to `All years` and remembers the previous single year so **All events** restores it.
- **Only together** requires the photo's tagged people to match the selected set exactly (selecting it with nobody chosen selects everyone).
- **Wake / resume:** on `visibilitychange` (becoming visible) or `pageshow` (`persisted`), `/tv.html` stops any active slideshow and reloads years, settings and edits while keeping still-valid year and people selections.

## 2. How it is built

### Recommended design: thin launcher around `<origin>/tv.html`

Do **not** duplicate the browse or slideshow UI unless the platform has no usable browser/WebView. A thin launcher opens `<origin>/tv.html` full screen so every TV brand automatically receives album updates without repackaging.

| Responsibility | Owned by `/tv.html` (`tv.js`) | Owned by the platform launcher |
| --- | --- | --- |
| Browsing, filters, series, slideshow, wake reload | Yes | No |
| One-time home album address entry, storage, Change & Forget | No | Yes |
| Strict origin & redirect allow-list (lock to chosen album) | No | Yes |
| TLS certificate validation (refuse invalid certs) | No | Yes |
| Initial WebView focus & D-pad / media key forwarding | Handles `document` `keydown` once focused | Must focus WebView and forward `Back` / `PlayPause` as DOM keys |
| Exit on Back from the year row | Calls `window.tizen` only | Must provide an exit path (Android double-Back/Menu dialog; webOS TV Home button) |
| Keep screen awake during viewing | Calls `webapis.appcommon` (Samsung only) | Platform screen-awake control (e.g. Android `FLAG_KEEP_SCREEN_ON`) |
| 8-second timeout and offline retry UI before page loads | Handles post-load reload errors only | Must show loading screen, offline/error UI, Retry, Change address, and Exit |

### Native-app HTTP contract (only when a platform has no WebView)

If you must build a native reader (for example on Apple TV tvOS or Roku), fetch only these unauthenticated, read-only JSON endpoints with `cache: 'no-store'` and no cookies:

| Endpoint | Purpose | Key JSON fields |
| --- | --- | --- |
| `GET /api/library` | Year index | `years`: `[{year: "2026", events: 12, photos: 84, url: "/api/library/year/2026"}]` (drop entries with `photos <= 0`) |
| `GET /api/library/year/<YYYY>` | Events in one year (fetch up to 3 years in parallel for "All years") | `events`: `[{id, title, place, start, end, kind ("day"\|"trip"), cover, hiddenPhotos, stacks, photos: [{id, date, src, preview, thumb, width, height, focus, people, selections}]}]` |
| `GET /api/album-edits` | Live edits snapshot applied across all loaded years | `edits`: `{[eventId]: {title?, place?, kind?, cover?, deleted?, hiddenPhotos?, stacks?}}` |
| `GET /api/settings` | Album name & family members | `site` (album title), `members`: `[{id, name, aliases, kind}]` |

**Exact visibility, filtering and stacking algorithm (apply in this order):**

1. Merge `edits[event.id]` onto each event (`Object.assign({}, event, edits[event.id] || {})`). Skip the event if `deleted` is true, or if `trips` mode is on and `kind !== 'trip'`.
2. Remove any photo whose `id` is in `event.hiddenPhotos`.
3. Map each photo's `people` and `selections` strings (trimmed, Unicode NFC, case-folded) through each member's `aliases` to a deduplicated set of member IDs.
   - When `people` filter is empty ("Everyone"): keep all remaining unhidden photos (including untagged ones).
   - When `mode === 'any'`: keep photos containing at least one selected member ID.
   - When `mode === 'all'` ("Only together"): keep photos whose member ID set has the exact same size and members as the selected set (no missing members and no extra tagged family members).
4. If no photos remain, skip the event.
5. **Series stacking (`stackTiles`):** Each entry in `event.stacks` has `{cover: photoId, photos: [photoId, ...]}` (ordered).
   - Intersect `stack.photos` with the remaining matching photos in their original order.
   - If the intersection has 2 or more photos, keep only one representative tile: `stack.cover` if it is in the intersection, otherwise the **first** photo in the intersection (so hiding or filtering out a stack's shown photo promotes the next matching frame instead of breaking the series). Hide the rest of that stack from the slideshow.
   - If the intersection has 1 photo, show it as a single photo; if 0, skip the stack.
6. Event cover: pick the photo matching `event.cover` if still visible after step 5, otherwise the first visible photo. Use `preview || thumb || src` for 4:3 cards (cropping around `photo.focus` `[x, y]` in `0..1`, defaulting vertical crop to `0.35` when no focus is set), and `src || preview` for full-screen slides.
7. Sort visible events by `start` descending (newest first).

## 3. Security rules (apply to every brand)

Every launcher must implement this exact origin parser before saving an address and on every navigation (including redirects):

1. **Syntax:** Trim whitespace, require an explicit scheme (`https://` or `http://`; reject bare hostnames without a scheme), strip at most one trailing `/`, and reject any non-empty path, query `?`, fragment `#`, or credentials `user@`. Strictly match `^https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?$`.
2. **Port:** If a port is given, it must be an integer from `1` to `65535`. Strip default ports (`:443` for `https`, `:80` for `http`) when normalising to `scheme://host[:port]`.
3. **Host allow-list:**
   - **IPv4 address:** Parse strictly as dotted-quad IPv4 (reject octal, hex, short or integer IP forms, and reject IPv6). Allow **only** RFC 1918 private LAN addresses: `10.0.0.0/8`, `172.16.0.0/12`, or `192.168.0.0/16`. Reject `127.0.0.0/8` (loopback), `0.0.0.0`, `169.254.0.0/16` (link-local), `100.64.0.0/10` (CGNAT), and all public IPv4 addresses. Both `https://` and explicit `http://` are allowed for RFC 1918 private IPv4 addresses.
   - **DNS hostname:** Total length ≤ 253, at least 2 dot-separated labels, each label matching `^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$` (case-folded), final label must not be all digits or `0x...`. Reject `localhost` and `*.localhost`.
     - Over `https://`: any valid DNS name with ≥ 2 labels (including `host.local`).
     - Over `http://`: **only** a two-label `.local` name (`<label>.local`), and **only** when the user explicitly typed `http://`. Reject all other hostnames over `http://`.
4. **No silent downgrade:** Never fall back from `https://` to `http://` when TLS fails.
5. **No certificate bypass:** Never call `handler.proceed()` or disable TLS verification on certificate errors. Show an error explaining that the TV does not trust the album's certificate.
6. **No privileged JavaScript bridges:** Never expose `@JavascriptInterface`, `allowFileAccess`, `allowContentAccess`, or native command bridges to the loaded page. Disable WebView cookies and mixed content.
7. **No private data in packages or Git:** Never commit household addresses, LAN IPs, certificates, signing keystores, TV device IDs, family names, or photos. Keep the album on the home LAN; load zero external scripts, fonts, or analytics.

## 4. Android TV and Google TV

Android TV and Google TV run the same Android APK (`minSdk = 24`, `compileSdk = 34`, `targetSdk = 34`, zero AndroidX dependencies required when extending `android.app.Activity`).

Vendor documentation:
- [Get started with TV apps](https://developer.android.com/training/tv/get-started/create)
- [Google TV & Android TV overview](https://developer.android.com/training/tv/get-started/google-tv)
- [Handle TV controllers (D-pad)](https://developer.android.com/training/tv/get-started/controllers)
- [Unsafe URI loading](https://developer.android.com/privacy-and-security/risks/unsafe-uri-loading) and [Insecure WebView native bridges](https://developer.android.com/privacy-and-security/risks/insecure-webview-native-bridges)
- [Network security configuration](https://developer.android.com/privacy-and-security/security-config)

### Project layout and Gradle files

```text
ourdays-android-tv/
├── settings.gradle.kts
├── build.gradle.kts
└── app/
    ├── build.gradle.kts
    └── src/main/
        ├── AndroidManifest.xml
        ├── java/dev/ourdays/tv/MainActivity.kt
        └── res/
            ├── drawable/tv_banner.png       # 320x180 px TV launcher banner (no family photos)
            ├── mipmap-xxhdpi/ic_launcher.png # 144x144 px app icon
            └── xml/network_security_config.xml
```

`settings.gradle.kts`:

```kotlin
pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { google(); mavenCentral() }
}
rootProject.name = "ourdays-android-tv"
include(":app")
```

`build.gradle.kts` (root):

```kotlin
plugins {
    id("com.android.application") version "8.5.2" apply false
    id("org.jetbrains.kotlin.android") version "1.9.25" apply false
}
```

`app/build.gradle.kts`:

```kotlin
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "dev.ourdays.tv"
    compileSdk = 34
    defaultConfig {
        applicationId = "dev.ourdays.tv"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "1.0.0"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
```

### Manifest and network security

`app/src/main/AndroidManifest.xml` (declares `leanback required="false"` and both `LEANBACK_LAUNCHER` and `LAUNCHER` so the same APK also installs and appears cleanly on Fire OS in Section 6A):

```xml
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-feature android:name="android.hardware.touchscreen" android:required="false" />
    <uses-feature android:name="android.software.leanback" android:required="false" />

    <application
        android:label="Our Days"
        android:icon="@mipmap/ic_launcher"
        android:banner="@drawable/tv_banner"
        android:allowBackup="false"
        android:networkSecurityConfig="@xml/network_security_config"
        android:theme="@android:style/Theme.DeviceDefault.NoActionBar.Fullscreen">
        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:screenOrientation="landscape"
            android:configChanges="orientation|screenSize|screenLayout|smallestScreenSize|keyboard|keyboardHidden|navigation|uiMode">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LEANBACK_LAUNCHER" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
```

`app/src/main/res/xml/network_security_config.xml`:

```xml
<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
    <base-config cleartextTrafficPermitted="false">
        <trust-anchors>
            <certificates src="system" />
        </trust-anchors>
    </base-config>
</network-security-config>
```

- **Local CA certificates (Android 7+):** By default Android ignores user-installed CA certificates. If a household manually installs its home album's CA on the TV, add `<certificates src="user" />` inside `<trust-anchors>`. Never bypass certificate errors in code.
- **Private-LAN HTTP opt-in:** Android's XML format does not support CIDR ranges (`192.168.0.0/16`) or `*.local`, and you must **never** hardcode a family's IP in the repository. Keep `cleartextTrafficPermitted="false"` for HTTPS builds. If a household intentionally runs HTTP on their LAN, set `cleartextTrafficPermitted="true"` only in their local build and rely on `MainActivity`'s Section 3 validation + `shouldOverrideUrlLoading` + `shouldInterceptRequest` so public HTTP hosts remain strictly impossible.

### Smallest working launcher (`MainActivity.kt`)

Extend `android.app.Activity` directly (matching the framework theme above, with no AppCompat dependency) and store the validated origin in private `SharedPreferences` (`"ourdays_tv"`, key `"album_origin"`). Implement **four** mutually exclusive UI states inside one `FrameLayout` (dark `#0f1714` background):

1. **Setup view:** D-pad focusable `EditText`, validation error `TextView`, **Save and open** button, plus **Forget saved address** and **Cancel** buttons when an origin is already saved.
2. **Loading view:** Shows `"Opening the album…"` and `"Connecting to your home server."` while starting an 8-second `Handler` timeout before calling `webView.loadUrl("$origin/tv.html")`. Keep `webView.visibility = View.GONE` with `webView.setBackgroundColor(Color.BLACK)` until load succeeds so there is no white flash.
3. **Offline / error view:** Shows the reason (`"The album is not reachable"`, `"Certificate error — this TV does not trust the album certificate"`, or `"Blocked an unexpected redirect"`), with D-pad buttons: **Retry** (focused by default), **Change album address**, and **Exit** (`finish()`). Whenever switching out of WebView to Error or Setup, call `webView.stopLoading()`, `webView.loadUrl("about:blank")`, and `webView.clearHistory()`.
4. **WebView:**
   - Settings: `javaScriptEnabled = true`, `domStorageEnabled = false`, `allowFileAccess = false`, `allowContentAccess = false`, `cacheMode = WebSettings.LOAD_NO_CACHE`, `mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW`, `mediaPlaybackRequiresUserGesture = false`, and `CookieManager.getInstance().setAcceptCookie(false)`. Never call `addJavascriptInterface`.
   - Window flag: `window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)` keeps the screen awake while the app is in foreground (Android automatically restores normal screensaver behaviour when the app is backgrounded or exited). Note: because JS bridges are forbidden, the launcher cannot toggle this per-slideshow without exiting; this is expected behaviour on Android TV.
   - **Per-load guard:** Track `loadToken: Int` and `loadFailed: Boolean` for each `loadUrl`.
   - `shouldOverrideUrlLoading(view, request)`: allow **only** when `request.url` matches the saved `origin` (scheme, host, effective port) and `path == "/tv.html"`. Otherwise set `loadFailed = true`, cancel timeout, stop loading, show the blocked-redirect error view, and return `true`.
   - `shouldInterceptRequest(view, request)`: parse `request.url`; if scheme/host/effective port do not match the saved `origin`, return an empty `403` `WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", emptyMap(), ByteArrayInputStream(ByteArray(0)))` so no external subresource can ever load.
   - `onReceivedSslError`: call `handler.cancel()`, set `loadFailed = true`, cancel timeout, and show the certificate error view.
   - `onReceivedError` (when `request.isForMainFrame`) and `onReceivedHttpError` (when `request.isForMainFrame && errorResponse.statusCode >= 400`): set `loadFailed = true`, cancel timeout, and show the offline/error view.
   - `onPageFinished(view, url)`: if `loadFailed` or `url == "about:blank"`, do nothing; otherwise cancel the 8-second timeout, show `webView`, hide the loading view, and call `webView.requestFocus()`.
   - **Key forwarding & Back handling (`targetSdk = 34`):**
     - On API 33+, register an `OnBackInvokedCallback` on `onBackInvokedDispatcher` (and override `onBackPressed()` for API 24–32) so Android never finishes the Activity on a single Back press while the WebView is visible.
     - Define a helper that dispatches a DOM `keydown` on `document` via `webView.evaluateJavascript`:
       ```kotlin
       fun sendDomKey(key: String, code: Int) {
           val js = "document.dispatchEvent(new KeyboardEvent('keydown',{key:'$key',keyCode:$code,which:$code,bubbles:true,cancelable:true}));"
           webView.evaluateJavascript(js, null)
       }
       ```
     - In `dispatchKeyEvent(event)`, **only when `webView.visibility == View.VISIBLE`** (let native Setup/Error/Dialog views handle their own keys untouched!):
       - `KEYCODE_BACK`: consume **both** `ACTION_DOWN` and `ACTION_UP`. On `ACTION_DOWN`, call `sendDomKey("Escape", 27)`. If a second Back arrives within 1.5 seconds (or the user presses `KEYCODE_MENU`), open a native `AlertDialog` with **Continue viewing**, **Change album address**, and **Exit app** (and on the first Back, show a short `Toast` `"Press Back again to exit or change address"` if desired so a user on the year row knows how to exit).
       - `KEYCODE_MEDIA_PLAY_PAUSE`, `KEYCODE_MEDIA_PLAY`, `KEYCODE_MEDIA_PAUSE`: consume both `ACTION_DOWN` and `ACTION_UP`; on `ACTION_DOWN`, call `sendDomKey("MediaPlayPause", 10252)`.
       - Let `DPAD_UP/DOWN/LEFT/RIGHT` and `DPAD_CENTER` pass to `super.dispatchKeyEvent(event)` first; if a specific TV's WebView fails to deliver `Enter` on `DPAD_CENTER`, consume `DPAD_CENTER` and call `sendDomKey("Enter", 13)` instead (never do both, or OK will double-fire).
   - **Wake / resume:** Call `webView.onPause()` in `onPause()` and `webView.onResume()` in `onResume()` so `tv.js`'s `visibilitychange` listener stops any slideshow and reloads fresh data on wake.

### Build, install and remove

1. Enable **Developer options** and **USB / Network debugging** on the TV (Settings → System → About → click Android TV OS build 7 times → Developer options → USB / Network debugging).
2. Build a debug APK from the project root:
   ```sh
   ./gradlew assembleDebug
   ```
3. Connect over the home network and install (replace the example IP):
   ```sh
   adb connect 192.168.10.25:5555
   adb devices
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   adb shell am start -n dev.ourdays.tv/.MainActivity
   ```
4. Remove from the TV:
   ```sh
   adb uninstall dev.ourdays.tv
   ```
   (Or uninstall from the TV's Settings → Apps → Our Days → Uninstall.)

## 5. LG webOS

LG webOS runs HTML/JS packaged apps (`.ipk`) built with LG's `@webos-tools/cli`. Target **webOS 4.0+** by writing ES5-compatible JavaScript in `launch.js` and feature-detecting `AbortController`.

Vendor documentation:
- [Web app types (packaged & hosted)](https://webostv.developer.lge.com/develop/getting-started/web-app-types)
- [webOS TV CLI (`@webos-tools/cli`)](https://webostv.developer.lge.com/develop/tools/cli-introduction)
- [Developer Mode app](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app)
- [Magic Remote](https://webostv.developer.lge.com/develop/guides/magic-remote) and [Back button (`keyCode === 461`)](https://webostv.developer.lge.com/develop/guides/back-button)

### Project layout

```text
ourdays-webos/
├── appinfo.json
├── index.html
├── launch.css
├── launch.js
├── icon.png         # 80x80 px
└── largeIcon.png    # 130x130 px
```

### Smallest working launcher

`appinfo.json`:

```json
{
  "id": "dev.ourdays.tv",
  "version": "1.0.0",
  "vendor": "Our Days",
  "type": "web",
  "main": "index.html",
  "title": "Our Days",
  "icon": "icon.png",
  "largeIcon": "largeIcon.png",
  "iconColor": "#213b32",
  "bgColor": "#0f1714",
  "resolution": "1920x1080",
  "disableBackHistoryAPI": true,
  "requiredPermissions": []
}
```

`index.html`, `launch.css` and `launch.js`:
- Keep CSS and JS in separate files (no inline styles or scripts) and include:
  ```html
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src https: http:; style-src 'self'; script-src 'self'">
  ```
- **Four states (1920×1080, dark `#0f1714` background, `#f5f2eb` text, ≥ 28 px body, ≥ 44 px heading, ≥ 5% overscan safe margins, clear 4 px focus ring):**
  1. **Setup view** (when `localStorage.getItem('ourdays_origin')` is empty or the user chose Change): text `<input>` for the origin, validation error line, **Save and open**, plus **Forget saved address** and **Cancel** when an origin is already saved.
  2. **Loading view:** `"Opening the album…"` with a focusable `"Change album address"` button (pressing **Down** or clicking it during a 1.5-second grace window cancels the probe and opens Setup — this ensures the user can change or forget the address even while the server is online!).
  3. **Offline / error view:** `"The album is not reachable"` with **Retry** (focused by default), **Change album address**, and **Exit** (`window.close()`).
  4. **Navigation to `/tv.html`:** Run an 8-second credential-free `HEAD` probe with `{ method: 'HEAD', mode: 'no-cors', redirect: 'manual', cache: 'no-store', credentials: 'omit' }`. Reject `response.type === 'opaqueredirect'` (blocks cross-origin redirects and HTTPS→HTTP downgrades during the probe). On success, call `location.replace(origin + '/tv.html')`.
- **Key handling in `launch.js`:**
  - Map `event.keyCode === 461 || event.key === 'Escape' || event.key === 'XF86Back'` (and `Backspace` **only when `document.activeElement` is NOT an `<input>` or `<textarea>`!**) to Back: on Setup while editing, return to the Offline/Error view; otherwise call `window.close()`.
  - Support both Magic Remote clicks and D-pad arrow focus movement between buttons.
- **Known limits of a thin webOS `location.replace()` launcher (state openly when testing):**
  - Because `mode: 'no-cors'` returns an opaque response (`status === 0`), `launch.js` cannot distinguish an HTTP 404/500 on `/tv.html` from 200, nor distinguish a TLS certificate error from an offline server (the webOS browser itself still refuses invalid TLS certificates during navigation).
  - Once `location.replace()` hands over to `<origin>/tv.html`, `launch.js` is unloaded: `tv.js` handles `keyCode === 461` to step back through slideshow → grid → year row, and the TV's **Home** button exits the app (since `tv.js` currently calls `window.tizen` only).
  - Hosted web pages cannot call webOS Luna power APIs directly, so screen-saver behaviour follows the TV's normal settings (or `navigator.wakeLock` if supported by that webOS version).

### Package, install and remove

1. Install LG's CLI on your computer:
   ```sh
   npm install -g @webos-tools/cli
   ares -V
   ```
2. On the LG TV, install **Developer Mode** from the LG Content Store, sign in with an LG Developer account, turn **Developer Mode** on (the TV restarts), and turn **Key Server** on. Note the TV IP and passphrase.
3. Register the TV and fetch its SSH key (replace the example name and IP):
   ```sh
   ares-setup-device
   ares-novacom --device my-lg-tv --getkey
   ```
4. Package, install and launch (keep the `.ipk` private and out of Git):
   ```sh
   ares-package ourdays-webos -o build/webos
   ares-install --device my-lg-tv build/webos/dev.ourdays.tv_1.0.0_all.ipk
   ares-launch --device my-lg-tv dev.ourdays.tv
   ```
5. Remove from the TV:
   ```sh
   ares-install --device my-lg-tv --remove dev.ourdays.tv
   ```

> [!WARNING]
> **Developer Mode expiration:** LG Developer Mode sessions expire after a fixed period (check the countdown in the Developer Mode app). When the timer runs out, LG automatically removes sideloaded apps. Renew the session before it expires, or plan an official LG Seller Lounge distribution if families need a permanent install.

## 6. Fire TV (Fire OS and Vega OS)

Amazon Fire TV devices run one of two different operating systems. Check the device's OS in **Settings → My Fire TV → About** before building.

### Option A: Fire OS (Android-based Fire TV devices)

Vendor documentation:
- [Fire TV WebView & hybrid app FAQ](https://developer.amazon.com/docs/fire-tv/web-hybrid-app-faq.html)
- [Connect to Fire TV through ADB](https://developer.amazon.com/docs/fire-tv/connecting-adb-to-device.html)

Fire OS runs standard Android APKs using the built-in Android WebView (no Google Play Services required).

1. Reuse the **exact Section 4 Android TV project** (which already uses `leanback required="false"`, both `LAUNCHER` and `LEANBACK_LAUNCHER`, and zero Google Play Services).
2. On the Fire TV, open **Settings → My Fire TV → About**, select the device name 7 times to reveal **Developer Options**, then enable **ADB Debugging** and **Apps from Unknown Sources**.
3. Build, sideload and uninstall with the same commands:
   ```sh
   ./gradlew assembleDebug
   adb connect 192.168.10.26:5555
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   adb shell am start -n dev.ourdays.tv/.MainActivity
   # To remove:
   adb uninstall dev.ourdays.tv
   ```

### Option B: Vega OS (Linux-based Fire TV devices, e.g. newer Fire TV sticks)

Vendor documentation:
- [Develop your app with Vega WebView](https://developer.amazon.com/docs/vega/2.0/develop-your-app-with-webview)
- [Vega Developer Tools & SDK](https://developer.amazon.com/docs/vega/2.0/overview)

Vega OS is Linux-based and does **not** install Android APKs.

1. Install the Amazon Vega SDK (`kepler` / `vega` CLI) following Amazon's current setup guide, and scaffold a minimal Vega WebView app (`manifest.toml`, `package.json`, and a single screen hosting the Vega `WebView` component).
2. Implement the same four states as Section 4:
   - First-run origin setup screen (stored locally in app storage, validated with Section 3 rules, with Forget/Change),
   - Loading screen (`"Opening the album…"`) with an 8-second timeout,
   - Offline/TLS error screen with Retry / Change address / Exit,
   - Full-screen Vega `WebView` pointing to `<origin>/tv.html` with navigation restricted strictly to `<origin>/tv.html`, zero JS-to-native privileged bridges, TLS errors refused, and remote D-pad / Back / Play-Pause forwarded to `document` in `/tv.html`.
3. Build, install on a developer-enabled Vega device and remove using the current Vega CLI commands (`vega build`, `vega run-app` / `vda install`, and `vda uninstall` — verify exact subcommand names against the installed SDK's `--help`).

## 7. Any other brand

Choose the first path that fits the television:

1. **The TV has a WebView or HTML5 TV app SDK** (for example Vidaa, Xumo/Titan HTML wrappers, or Linux smart-TV platforms):
   - Build the thin four-state launcher from Section 2: one-time origin setup + Section 3 validation, loading screen with 8-second timeout and Change-address escape hatch, offline/error retry view, full-screen WebView/browser frame locked to `<origin>/tv.html`, Back/Play-Pause key forwarding, and screen-awake handling.
2. **The TV has no usable WebView** (for example **Apple TV / tvOS** with [SwiftUI](https://developer.apple.com/documentation/visionos/destination-video) or **Roku** with [SceneGraph](https://developer.roku.com/dev/docs/getting-started)):
   - Build a read-only native reader implementing the Section 2 HTTP contract (`/api/library`, `/api/library/year/<YYYY>`, `/api/album-edits`, `/api/settings`) and the exact 7-step visibility/filtering/stacking algorithm in Section 2, obeying every Section 3 security rule.
3. **The TV has no open developer sideloading path or its browser is too slow:**
   - Plug an inexpensive Android TV / Google TV streaming box into an HDMI port and follow Section 4.

## 8. Verification checklist (Yes / No)

Run Part A on a development computer with a disposable fictional album first, then Part B on the physical TV. Never use real family photos while developing.

### Part A — Disposable fictional album (no TV required)

**Note on loopback vs LAN addresses:** `local_album.py` binds to `http://127.0.0.1:8770`, which is ideal for desktop browser checks, whereas a launcher obeying Section 3 rejects `127.0.0.1`. To test a Section-3-compliant TV launcher on your LAN, start a disposable album bound to your computer's private LAN IPv4 address using the example family:

```sh
# Plain HTTP disposable album on LAN (replace directory with a fresh temp folder):
album/.venv/bin/python album/home_album.py --family album/config/family.example.json --folder /tmp/tv-test-album --port 8770
# Add --https --address https://<your-lan-ip>:8770 to test TLS refusal with an untrusted certificate (Check A5).
```

- **Testing Check A3 (blocked redirect / downgrade):** Start a 3-line Python HTTP server on your LAN IP that answers `/tv.html` with `302 Location: https://example.com/` (and a second test redirecting `https://` to `http://`), point the launcher at it, and confirm the launcher refuses to follow.
- **Testing the webOS launcher on a desktop browser:** Serve `ourdays-webos/` via `python3 -m http.server 8090` (avoid `file://`, where `localStorage` and CSP behave differently from webOS) and open it in Chrome at `1920x1080`.

| # | Check | Pass (Yes / No) |
| --- | --- | --- |
| A1 | Launcher rejects bare hostnames (`album.local`), `http://example.com`, `http://127.0.0.1:8770`, `https://localhost:8770`, `file:///etc/hosts`, `javascript:alert(1)`, and URLs with paths, queries or credentials during address setup. | |
| A2 | Launcher accepts a valid `https://` FQDN or private LAN IPv4 origin (normalising default ports and trailing `/`) and opens `<origin>/tv.html`. | |
| A3 | If the server returns a `302` redirect to another host or downgrades `https://` to `http://`, the launcher blocks it and never navigates there. | |
| A4 | When the album server is stopped before launch, the launcher shows `"The album is not reachable"` within ~8 seconds with readable contrast, and OK retries successfully once the server starts. | |
| A5 | An untrusted or mismatched TLS certificate (`home_album.py --https` without trusting its CA) is refused cleanly (never bypassed). | |
| A6 | No household address, IP, signing key, certificate or photo exists in the built package or Git working tree. | |
| A7 | All browse zones work with keyboard/D-pad alone: filter row (`Refresh`, `All events`, `Trips`, `Everyone`, person, `Any selected` / `Only together`), year row (`Surprise me`, `All years`, years), and event grid; `Backspace` deletes text inside Setup without closing the app. | |
| A8 | Slideshow plays with title card, caption, progress bar; Left/Right step, OK/PlayPause pause and resume, Back returns to the same event card. | |

### Part B — Physical TV (separate LAN test album with fictional photos)

| # | Check | Pass (Yes / No) |
| --- | --- | --- |
| B1 | Cold launch after a full TV reboot opens the album with no laptop connected. | |
| B2 | Every physical remote button matches Section 1 (Up, Down, Left, Right, OK, Back, Play/Pause); no key triggers twice. | |
| B3 | Switching `All events` ↔ `Trips`, `All years` ↔ single year, one person, two people, `Only together`, empty result, `Everyone`, and `Surprise me` all keep covers, counts and slideshows consistent. | |
| B4 | Hiding a photo or removing an event on the admin page while the TV sleeps removes it from the TV as soon as the TV wakes. | |
| B5 | A hidden cover in a series never reappears in the card grid, slideshow or `Surprise me`. | |
| B6 | Disconnecting Wi-Fi or stopping the server shows the offline message; restoring it and pressing OK recovers without reinstalling. | |
| B7 | Screen-awake behaviour matches the platform chapter (stays awake during viewing on Android/Fire OS and returns to normal on exit/background; known webOS limit documented). | |
| B8 | The user can change or forget the saved album address even while the album server is online, and can uninstall the app cleanly. | |
