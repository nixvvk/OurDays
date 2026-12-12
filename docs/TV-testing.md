# Test the Samsung TV launcher

This work depends on the public wrapper in `tv/` and the matching TV page in `album/dist/`. It targets local developer installation. It has passed desktop tests. A physical Samsung TV test and a signing profile are still required.

## Make a private staging folder

Use the origin that serves the album’s TV page on your home Wi-Fi. On the TV, check that the browser can open the same origin followed by `/tv.html`. The TV must trust the certificate when using HTTPS. The Mac and TV have separate trust stores. HTTP exposes album traffic on the network.

From the project root, substitute your home origin in this command.

```sh
python3 scripts/stage-tv.py https://album.local --unsigned
```

This produces a fresh folder under the ignored `build/samsung/` directory and, with the flag above, a separate unsigned archive for inspection. The script accepts a single .local hostname or a private IPv4 address. It copies only the widget resources, restricts network access and navigation to the selected destination, and writes the private TV URL into the staging folder. Keep the entire folder and any packages private. Sign the staging folder using a Samsung TV certificate profile that includes the target device. The unsigned archive cannot be installed directly.

The launcher sends a credential-free HEAD request and navigates to the album’s own TV page. An opaque response only establishes reachability. Verify the page exists before packaging. The launcher can recover from a timeout with OK. Once the page loads, it handles the remote keys. Check Back at the year strip and playback keys on the real device because hosted pages have limited Tizen API access.

## Desktop checks

```sh
python3 scripts/test-tv-stage.py
node --test scripts/test-tv-launch.cjs album/test_tv.cjs
python3 scripts/check-tv-browser.py
```

The browser check uses an isolated Chrome profile and two temporary loopback ports. Set `CHROME` to an existing Chrome executable if it is outside the standard macOS location. The fixture contains one imaginary event and uses the app icon as its only picture. No TV, real library, network share or Samsung account is needed for these checks.

## Physical TV checklist

1. Follow [Samsung’s TV setup instructions](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-device.html) on the TV. Enter the development computer’s current LAN address. Keep the TV on the same home network.
2. The owner signs into their Samsung account in Certificate Manager. Follow [Samsung’s certificate guide](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html). Keep the signing keys, password and device ID out of the repository.
3. After the owner authorizes installation, test launch, year and event navigation, slideshow, pause, Back, offline recovery and relaunch.
4. Record the successful device steps in the wrapper README after this test. Never include a household address, device ID, real image or certificate.
