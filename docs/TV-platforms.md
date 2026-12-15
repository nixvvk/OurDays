# Bringing Our Days to another TV

The test for a new TV app is simple. A child or grandparent can pick a person, find a trip and start the slideshow with the remote. A week later they can do it again without someone opening a laptop.

**Available today** — The [TV page](../album/dist/tv.html) runs on the home album. The [Samsung launcher](../tv/README.md) has been tested on one Tizen 10 TV. The other platforms below are proposals. There are no downloads for them. For step-by-step instructions to build, secure and sideload a launcher for Android TV / Google TV, LG webOS, Fire TV or another brand, see [Build an Our Days TV app for another brand](guides/build-a-tv-app.md).

## Decide what to try next

Ask prospective testers which **operating system** their TV or streaming box runs and whether they can volunteer a device. A box can bring the album to an older TV through HDMI. Count households that could actually try a build. Avoid collecting serial numbers, addresses or viewing history.

| Priority | Platform | First experiment | What could change the decision |
| --- | --- | --- | --- |
| 1 | Android TV and Google TV | Try one [Android TV app for both](https://developer.android.com/training/tv/get-started/google-tv). Open the TV page in a restricted WebView. Test a TV and a streaming box. | If the remote loses focus or the page struggles on a low-memory box, measure the problem before considering a native screen. |
| 2 | LG webOS | Start with LG’s [hosted web app](https://webostv.developer.lge.com/develop/getting-started/web-app-types). Check [pointer and arrow navigation](https://webostv.developer.lge.com/develop/guides/magic-remote) and [Back](https://webostv.developer.lge.com/develop/guides/back-button). | [Developer Mode](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app) can expire and remove test apps. Establish a lasting installation route before recommending it to families. |
| Based on requests | Fire TV | Identify the OS first. Evaluate [Fire OS WebView](https://developer.amazon.com/docs/fire-tv/web-hybrid-app-faq) and [Vega WebView](https://developer.amazon.com/docs/vega/2.0/develop-your-app-with-webview) separately. | Require a launch and remote test on each target before claiming support. |
| Based on requests | Apple TV or Roku | Plan a native reader using [SwiftUI on tvOS](https://developer.apple.com/documentation/visionos/destination-video) or [Roku SceneGraph](https://developer.roku.com/dev/docs/getting-started). | First agree on a read-only data contract and tests for visibility, series and edits. Maintaining a second implementation needs regular device testers. |

If a family can lend an LG before an Android device is available, start there. A successful browser test is useful evidence even without a packaged app.

## Try the experience before building

1. Follow [album setup](../album/SETUP.md) to install the dependencies. From `album/`, run `.venv/bin/python local_album.py` on macOS or Linux, or `.venv\Scripts\python.exe local_album.py` on Windows. Open the printed album address with `/tv.html` appended. This sample uses fictional photos and listens on the computer’s loopback interface.
2. For a real TV, use a separate home-network test album with fictional pictures. Open the same path on the TV if it has a browser. The TV needs its own route to the album and must trust its HTTPS certificate. The computer’s loopback address will not work there.
3. Give someone the remote and ask them to find a trip with two people, pause on a picture and go back. Record where they need help. If a browser bookmark already works well, keep it as a fallback.

## Build a small launcher

Keep browsing, series, edits and person selection in [the shared page](../album/dist/tv.js). The launcher owns connection setup, focus, remote input and the app lifecycle. Inspect the [Samsung launch flow](../tv/launch.js) for the timeout, retry and exit behavior. Its reachability probe cannot establish that the album loaded. Verify that the first card or the empty-album message appears.

1. **Choose a destination.** For a private prototype use a locally staged HTTPS origin and keep the package out of Git. A public build needs one-time setup on the TV, a way to forget the album and a way to change it. Start with entering the address once. Consider phone-assisted pairing if typing is the main obstacle. Pairing would require a separate design and review.
2. **Limit access.** Open only the selected home album’s `/tv.html`. Validate the [parsed origin](https://developer.android.com/privacy-and-security/risks/unsafe-uri-loading) including scheme, hostname and port, including after redirects. Keep the server restricted to the home network. Stop on certificate errors. Avoid [privileged JavaScript bridges](https://developer.android.com/privacy-and-security/risks/insecure-webview-native-bridges). Keep administrator credentials, originals, analytics and family images out of the app package and logs.
3. **Give the page focus.** For Android, follow the [TV launcher setup](https://developer.android.com/training/tv/get-started/create), declare TV support and make touch optional. Check [local network permissions](https://developer.android.com/privacy-and-security/local-network-permission) for the target SDK and test refusal and recovery. Confirm every action works with a [directional pad](https://developer.android.com/training/tv/get-started/controllers). On LG, switch between the pointer and arrows midway through a slideshow.
4. **Handle each key once.** Let the page consume an action when possible. Up from years reaches Trips. OK opens or pauses. Back returns from playback to the selected card, then to years, then exits. Respect the system Home action. On wake, recheck the connection and refresh edits before redisplaying a photo.
5. **Plan distribution early.** Document the SDK, package, signing steps, update path and uninstall procedure. Verify current store rules before promising distribution. A reviewer needs a fictional album they can reach without access to a household. Keep signing keys private.

For a native reader, agree with the server maintainer on a versioned response that returns only visible data. Today the web page reads `/api/library`, the year URLs it returns and `/api/album-edits`. Use [the existing fixtures](../album/test_tv.cjs) to check the order of operations. Apply edits and visibility rules, filter people, then choose the matching frame in each series. A hidden cover must never reappear in a slideshow or in Surprise me.

## Before calling a platform supported

Run the [desktop checks](TV-testing.md) first. Then test a real remote and a cold launch after a reboot. Publish a short report with the OS version, device class, app revision, installation method, what passed and what remains untested.

- Switch between All events and Trips, all years and a single year. Try one person, two people, Only together, an empty result and Everyone. Check covers, counts and Surprise me against the same selection.
- Remove a test event or hide a test photo during sleep. Verify it stays out after wake. Try a disconnected server, lost Wi-Fi, a certificate failure and recovery with OK.
- Measure time to first picture, the first all-years view and repeated navigation on a large fictional album. Watch a full slideshow and check memory use and focus after returning.
- Ask a second household to install without developer help and try again a week later. Ask what they watched together and what got in the way. A voluntary answer is enough. No tracking is needed.
