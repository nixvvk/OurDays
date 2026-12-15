# Our Days on a Samsung TV

The app opens the read-only `/tv.html` view on your home server. The TV needs a connection to that server whenever you use the app. The package contains the server address, an icon and the launcher. Keep the package private.

We tested version 1.0.3 on a Samsung TV running Tizen 10.0. The album and covers loaded over HTTPS and simulated remote keys worked. The physical remote was checked on 1.0.2. The Mac can disconnect after installation.

For other platforms, see [Bringing Our Days to another TV](../docs/TV-platforms.md) and the step-by-step [building guide for other TV brands](../docs/guides/build-a-tv-app.md).

## Browse with the remote

From the year row press **Up** to reach **Trips**. Press **OK** to see trips from all years. Use **Down** to return to the year row and choose a year, or **All events** to bring back days at home.

On the top row move right to a name and press **OK** to select it. Press **OK** on other names to add them. **Any selected** shows photos with at least one of those people. Switch it to **Only together** for pictures with all selected people and no other tagged family members. Choosing **Only together** before choosing names looks for the whole family. **Everyone** clears the people filter. Matches use the tags already in your album.

Press **Down** twice from the top row to reach the pictures. Press **OK** to open or pause and **Back** to return. The people and trip filters apply to covers, slideshows and **Surprise me**. Reloading the TV page starts fresh.

For recent changes, go to the far left of the top row and choose **Refresh**. Returning from another app also refreshes the list and applies the family's chosen design template (**Light**, **Dark**, or **Christmas** on menus; slideshows stay dark with zero animations). Photos without a known year appear in **Old photos** at the end of the year row, and year-only photos show the year alone. Your selected year and people stay selected if still available. After a server update, fully exit and reopen the app once if the button is missing. No new signed package is needed when your album address stays the same.

## Before you begin

- Open your album's `/tv.html` in the TV browser. Check that the TV can resolve the hostname and trusts the HTTPS certificate. Trust settings on the Mac do not carry over to the TV.
- Connect the TV and development computer to the same home network. Note both IP addresses. The TV's developer dialog takes the **computer's address**. Commands on the computer take the **TV's address**.
- Install the [Tizen command-line tools and Samsung Certificate Extension](https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/installing-tv-sdk.html). You also need Certificate Manager and a Samsung account.

### Choose the address the TV can reach

Our Tizen 10 test exposed two separate issues. A `.local` name worked on the Mac but failed on the TV. Using the server's private IP address reached the server, but the TV did not trust its home certificate.

- Prefer HTTPS with a hostname or IP address covered by a certificate the TV trusts.
- With a trusted certificate for your own DNS name, use that exact HTTPS address when staging (for example `https://photos.example.org`). Check that the TV resolves it to your home server on the LAN. Staging checks the address format only. Keep the album on your home network.
- If the TV cannot resolve a `.local` name, try the server's private IPv4 address. A DHCP reservation helps keep it stable.
- If the server already offers HTTP and you accept unencrypted traffic on the home network, you can explicitly stage a TV-only address such as `http://192.168.10.8`. That worked in our test. Anyone able to intercept that traffic could see or change it. The launcher never falls back to HTTP on its own.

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

If an older build shows a black screen, rebuild and reinstall with the same signing profile. Version 1.0.2 includes a separate stylesheet so Tizen can display the connection error and retry instructions even when the server is offline.
