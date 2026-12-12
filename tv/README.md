# Samsung TV app for the album

A tiny wrapper app. It gives the album an icon on the TV home screen and passes the remote's arrows, OK and Back to the album's TV view (`/tv.html` on the home server). All the real code is in `album/dist/tv.*`; this folder only opens it.

The one family-specific setting is the `ALBUM` address at the top of `index.html`.

Status: written but **not yet installed on a TV**. The steps below follow Samsung's usual developer install route and community guides; expect to adjust details for your TV model and Tizen Studio version.

## Before you start

- The TV view must be deployed on the home server (`http://<server>/tv.html` opens in a browser).
- Computer and TV on the same home network.
- A Samsung account (free), needed to create the signing certificate.

## 1. Install the tools on the computer

Install Tizen Studio (with CLI) from Samsung's developer site. In its Package Manager add **TV Extensions** and **Samsung Certificate Extension**.

## 2. Put the TV in developer mode

1. On the TV open **Apps**.
2. Open App Settings and enter `12345` with the remote (on some models: press 1, 2, 3, 4, 5 while on the Apps screen).
3. Switch **Developer mode** on and enter the **computer's** IP address.
4. Restart the TV (hold the power button until it reboots).

## 3. Connect and create the certificate

1. In Tizen Studio's Device Manager, add the TV by its IP address and connect.
2. In Certificate Manager create a **Samsung** certificate profile (not a Tizen one). Sign in with the Samsung account. For the distributor certificate, include the TV's DUID (Device Manager can fill it in; it is also under Support > About on the TV).
3. Keep the author certificate file and its password somewhere safe, outside this repository. Updates must be signed with the same author certificate.

## 4. Build and install

From this folder, with the profile name you chose:

```bash
tizen package -t wgt -s <profile-name> -- .
tizen install -n "Our Days.wgt" -t <tv-device-name>
```

The app appears in the TV's app list. Add it to the home screen: highlight it, hold OK, choose "Add to Home".

## Known limits

- Developer mode can switch itself off after a TV firmware update; the app may then need reinstalling.
- The certificate is tied to this TV. Another TV needs its DUID added and a new package.
- Never commit certificates, passwords or the `.wgt` file.
