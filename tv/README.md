# Our Days on a Samsung TV

The app opens the read-only `/tv.html` view on your home server. The TV needs a connection to that server whenever you use the app. The package contains the server address, an icon and the launcher. Keep the package private.

## Before you begin

- Open your album's `/tv.html` in the TV browser. Check that the TV can resolve the hostname and trusts the HTTPS certificate. Trust settings on the Mac do not carry over to the TV.
- Connect the TV and development computer to the same home network. Note both IP addresses. The TV's developer dialog takes the **computer's address**. Commands on the computer take the **TV's address**.
- Install the [Tizen command-line tools and Samsung Certificate Extension](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/installing-tv-sdk.html). You also need Certificate Manager and a Samsung account.

Run the commands below from the repository root. These paths assume the default macOS installation. Replace the example addresses.

```sh
export PATH="$HOME/tizen-studio/tools/ide/bin:$HOME/tizen-studio/tools:$PATH"
tizen version
sdb version
```

## Enable Developer Mode and connect

1. On the TV, open **Home → Apps** and scroll down to **App Settings**. Stay on that screen.
2. On the [small Samsung remote](https://www.samsung.com/ae/support/tv-audio-video/navigate-your-samsung-tv-using-the-smart-remote-control/), briefly press the settings/123 button. If a menu appears, select **123** or press the button again until the keypad appears. Use the ring and centre button to enter **1 2 3 4 5**.
3. Switch **Developer Mode** on. Enter the computer's IP address in **Host PC IP**. Select **OK** at the bottom.
4. With the TV on, [hold Power until the TV restarts](https://www.samsung.com/ca/support/tv-audio-video/reset-my-samsung-tv/) and the Samsung logo reappears. Reopen Apps and look for **Develop Mode**. See [Samsung's connection guide](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-device.html) for screenshots.
5. On the computer, replace the example IP with the TV's current address.

```sh
tv=192.168.10.25:26101
sdb connect "$tv"
sdb devices
```

Look for your TV with the state `device`. If it refuses the connection, verify the host address and restart the TV first. If the TV has restarted and the connection still fails, check `sdb devices`. When no other devices are using the bridge, restart the local bridge and reconnect.

```sh
sdb kill-server
sdb start-server
sdb connect "$tv"
sdb devices
```

## Create the signing profile

In Certificate Manager click **+ → Samsung → TV**. Create a profile called `OurDays`. Create an author certificate and sign in to Samsung yourself. Create a distributor certificate with **Public** privileges. Include the connected TV's device ID (DUID) using **+** if needed, then finish the wizard. [Samsung's certificate guide](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html) shows each screen.

Keep the author certificate and password safe for future updates. Never commit credentials, device IDs, screenshots or signed packages.

## Build and install

Use the origin of your album, without `/tv.html`. The staging script writes a fresh private folder under `build/samsung/` and limits the launcher to the selected host. Leave the tracked files in `tv/` unchanged.

```sh
umask 077
stage=$(python3 scripts/stage-tv.py https://album.local)
out=$(mktemp -d "$PWD/build/samsung/private.XXXXXX")
tizen build-web -out "$out/result" -- "$stage"
tizen package -t wgt -s OurDays -o "$out" -- "$out/result"
```

Check the package filename printed by Tizen. In our Tizen 10 test, `Our Days.wgt` transferred successfully but installation failed with an empty platform log. A copy named `OurDays.wgt` installed immediately. The name on the TV stays **Our Days**. [Samsung's TV command-line guide](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/command-line-interface.html) specifies the full application ID for launch.

```sh
cp "$out/Our Days.wgt" "$out/OurDays.wgt"
tizen install -s "$tv" -n OurDays.wgt -- "$out"
tizen run -s "$tv" -p OurDaysTv1.OurDays
```

Test the arrows, OK, pause and Back on your TV. If startup stalls, check the address from the TV browser and press OK to retry. See the [TV testing notes](../docs/TV-testing.md) for a desktop test using fictional pictures.
