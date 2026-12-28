---
title: Code signing policy
summary: Which downloads of Our Days are signed and by whom, how a signed Windows build is made from the public source, who approves it, what the app sends, and how to remove it.
type: reference
audience: [family, developer, agent]
sources: [.github/workflows/windows-package.yml, scripts/package-windows.py, scripts/package-preview.sh, windows/Desktop/Desktop.csproj, PRIVACY.md]
verified: 2eca70a
---

# Code signing policy

A signature shows who published a program and that nobody changed it afterwards. It does not promise that the program has no mistakes.

## What is signed today

**The Mac app, from Preview 5 on.** Preview 4.4 and earlier have no publisher signature on Windows, and a local (ad hoc) signature on the Mac. From Preview 5 on, the Windows app comes only through the Microsoft Store, after Microsoft's review.

| Download | Who signs it | State |
| --- | --- | --- |
| Windows app from the Microsoft Store | Microsoft, after its own check | Being prepared for Microsoft's review. It is not in the Store yet. |
| Windows app as a ZIP on the release page, `OurDays.exe` | Nobody | Up to Preview 4.4. Windows warns about an unknown publisher. Later releases have no such ZIP. |
| Mac app, `Our Days.app` | The maintainer, with an Apple Developer ID. Apple also checks the app. | Signed and checked by Apple from Preview 5 on. An app that you build yourself has only a local signature. |
| The album service and its Docker image | Nobody. You build them from this source. | |

SignPath Foundation, which signs open source programs for free, declined our first application on 23 December 2026: the project is not widely known yet. We may apply again. For the ZIP, compare the SHA-256 checksum on the release page with your download.

## How a Windows build is made

1. A release starts from a tag in this public repository. The maintainer decides about each tag.
2. The workflow [`windows-package.yml`](../.github/workflows/windows-package.yml) checks out that tag on a fresh machine of GitHub. It refuses when the tag and the version of the app differ.
3. It runs the importer checks, builds one program, and checks its product name, company and version.
4. [`package-windows.py`](../scripts/package-windows.py) makes the ZIP with the licence, the guide and Microsoft's notices, and writes its SHA-256 checksum. The run also records the exact commit.
5. The Store package will be built on GitHub from the same tagged source. The maintainer decides when it is sent to Microsoft, and Microsoft signs it after its check.

`OurDays.exe` contains our code and the parts of Microsoft .NET that run it. It has no other third-party packages. [Third-party notices](../THIRD-PARTY-NOTICES.md#importers-and-television) say which parts of .NET are not open source.

## Who does what

| Role | Who | What they do |
| --- | --- | --- |
| Authors | The [contributors](https://github.com/nixvvk/OurDays/graphs/contributors). AI agents write most of the code, under the maintainer's account or as co-authors. | Propose changes as pull requests. |
| Reviewer | The lead agent, by the rules in [AGENTS.md](../AGENTS.md#review-and-merging) | Reads every change, runs the tests, and merges. Works with the maintainer's permission. |
| Approver | [@nixvvk](https://github.com/nixvvk), the maintainer | A person. Decides about each release and about everything that is sent to the Microsoft Store. |

Everyone who can change the repository or the store account must use sign-in with a second factor.

## What the app sends

The apps send nothing to another computer unless the person who uses them asks for it. Photos go only to the album address that you enter, after you press the send button. There is no telemetry, and there are no accounts of ours. Our [privacy policy](https://ourdays.dev/privacy.html) covers the apps, the album and the website, and [What stays private](../PRIVACY.md) has the technical details.

Windows itself can report a crash of any program to Microsoft. You control that in the Windows settings.

## Remove the app

The Windows app has no installer and does not change Windows settings. [Remove the Windows app](../windows/README.md#remove-the-app) lists the three folders to delete. On a Mac, move the app to the Trash. Photos that you already sent stay in your album.

## Report a problem

If a signed file looks wrong, or you think that a signature was misused, write to us [privately](../SECURITY.md). We look into it, and whoever issued a certificate can cancel it.
