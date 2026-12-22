# Test the Samsung TV launcher

See the [installation guide](../tv/README.md) for the Samsung remote, connection, signing and installation steps. These checks cover the launcher in `tv/` and the TV page in `album/dist/`.

## Make a private staging folder

Use the origin that serves the album’s TV page on your home Wi-Fi. On the TV, check that the browser can open the same origin followed by `/tv.html`. The TV must trust the certificate when using HTTPS. The Mac and TV have separate trust stores. HTTP exposes album traffic on the network.

From the project root, substitute your home origin in this command.

```sh
python3 scripts/stage-tv.py https://album.local --unsigned
```

This produces a fresh folder under the ignored `build/samsung/` directory and, with the flag above, a separate unsigned archive for inspection. Use HTTPS for a fully qualified DNS name. Private IPv4 addresses and single-label `.local` names also support explicit HTTP. The script copies only the widget resources, restricts network access and navigation to the selected destination, and writes the private TV URL into the staging folder. Keep the entire folder and any packages private. Sign the staging folder using a Samsung TV certificate profile that includes the target device. The unsigned archive cannot be installed directly.

The launcher sends a credential-free HEAD request and navigates to the album’s own TV page. An opaque response only establishes reachability. Verify the page exists before packaging. The launcher can recover from a timeout with OK. Once the page loads, it handles the remote keys. Check Back at the year strip and playback keys on the real device because hosted pages have limited Tizen API access.

## Desktop checks

```sh
python3 scripts/test-tv-stage.py
node --test scripts/test-tv-launch.cjs album/test_tv.cjs
python3 scripts/check-tv-browser.py
```

The browser check uses an isolated Chrome profile and two temporary loopback ports. Set `CHROME` to an existing Chrome executable if it is outside the standard macOS location. The fixture has two fictional trips and a home day across two years, with the app icon as the only picture. Check that changing years, the person selection, exact matching and Surprise me all respect the same filters. No TV, real library, network share or Samsung account is needed for these checks. The check takes a few seconds and also runs in CI. When it fails, it names the step where the page stopped. It also fails when the page asks for an address that the fixture does not answer, so a new request of the TV page needs an answer in the fixture.

The offline case drops the first network probe and checks the rendered foreground, background and retry instructions. Keep the launcher CSS and JavaScript in separate files. The Tizen 10 widget blocked inline styles, leaving black text on a black screen. With the server available the second case checks navigation, playback, pause and Back.

## Physical TV checklist

1. Follow [Samsung’s TV setup instructions](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-device.html) on the TV. Enter the development computer’s current LAN address. Keep the TV on the same home network.
2. The owner signs into their Samsung account in Certificate Manager. Follow [Samsung’s certificate guide](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html). Keep the signing keys, password and device ID out of the repository.
3. After the owner authorizes installation, test launch, year and event navigation, slideshow, pause, Back, offline recovery and relaunch.
4. Record the successful device steps in the wrapper README after this test. Never include a household address, device ID, real image or certificate.
