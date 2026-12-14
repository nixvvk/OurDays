---
name: album-photo-screening
description: Decide which photos must be held back from the family album: nudity or explicit content, intimate or medical photos, documents and screens with personal data, embarrassing or accidental shots, screenshots and junk. Use during any upload or import review, before publishing.
---

# Screening: what does not go into the album

The album is opened by the whole family, children and guests on the home network included. A photo that is fine in one adult's private library may not belong here. Screening happens before publishing, on every batch.

## The rule

**When unsure, hold it back.** A held photo costs nothing: the original stays in the owner's library and can be added later. A wrongly published photo has already been seen.

Holding back means: leave it out of the publish plan. Never delete or edit the original, never move it in the photo library.

## Categories to hold back

| Code | What | Default |
|---|---|---|
| `explicit` | Nudity, sexual content, erotic or suggestive poses, at any age | Always hold. Do not ask in detail; list the photo ID only. |
| `child-undressed` | Children in the bath, undressed, in underwear, nappy changes, breastfeeding | Always hold, however innocent. A parent may add one deliberately later through the site. |
| `intimate` | Underwear, lingerie, swimwear close-ups, bedroom or bathroom mirror selfies, people asleep or undressing | Hold. |
| `medical` | Injuries, wounds, rashes, surgery, scans, hospital beds, test results | Hold. |
| `document` | Passports, IDs, bank cards, tickets, contracts, prescriptions, letters, whiteboards with private data, screens showing messages or accounts | Hold. Never copy the text into chat or a log. |
| `screen-junk` | Screenshots, memes, saved images from the internet, receipts, parking spots, QR codes, product photos for shopping | Hold. |
| `accidental` | Pocket shots, floor, lens covered, fully blurred or black frames | Hold. |
| `embarrassing` | Someone crying, sick, drunk, mid-sneeze, visibly distressed, or clearly not wanting to be photographed | Hold and ask the person shown, or a parent for a child. |
| `others` | Strangers or other people's children as the main subject, classmates, colleagues, a party at someone else's home | Hold unless a family member is clearly the subject. |
| `distressing` | Accidents, dead animals, violence, funerals, anything a child should not come across | Hold and ask. |
| `asked-not-to` | Anything a person in the photo has asked not to share | Always hold. |

"Weird" is covered by `embarrassing`, `accidental` and `distressing`. If a photo makes you hesitate and fits no row, hold it under `unsure`.

## Not a reason to hold

When enabled, the optional check can flag ordinary swimwear. Swimwear, shorts or the location alone are not reasons for a person to reject a photo. Only an administrator should resolve a private hold.

Ordinary beach and pool photos of dressed family members in normal swimwear, a baby's face, a messy room, a family photo with a sign or poster in the background, a slide at a school event. The server's document check sometimes flags these; mark them not-a-document only after looking.

## Procedure

1. **Use what the server already tells you.** In the batch plan, statuses `document` and `similar` and everything under `review` need a decision.
2. **Look at every candidate before publishing**, using the preview images the upload service provides. Screening by filename or date is not screening.
3. **Privacy of the check itself.** Do not send photos to any outside recognition or moderation service. If you are a cloud-hosted assistant, looking at a preview sends that image to your provider: confirm once with the library owner that they accept this. If they do not, they review the previews themselves on the upload page and you only apply their decisions.
4. **Decide per photo:** publish, or hold with one category code.
5. **Do not describe held photos.** In chat, plans and logs write only the photo ID or filename and the category code. No description of bodies, injuries or document contents.
6. **Report held photos to the owner** as a short list grouped by category, and let them release any by saying so. `explicit` and `child-undressed` are not released through an agent: a parent adds such a photo personally, if at all.
7. **Record counts by category** in `CONTENT-LOG.md` (skill `album-record-change`).

## Bulk and automated runs

A pipeline that uploads thousands of photos must keep the same order: **screen, then publish**.

- Never let a script publish every `ready` photo on its own. The server's `ready` status says nothing about nudity, intimacy or embarrassment.
- Per batch: build contact sheets of the candidates, screen them (you with the owner's consent, or the owner), remove the held ones from the plan, then publish.
- If the owner chooses to publish first and review later, that is their decision: record it in `CONTENT-LOG.md` as "screening pending", and do the pass over the published photos before the session is called finished. Anything found is removed in the editor and logged as `removed after publication`.
- When the document check flags a large share of a library (shirts, signs and screens in the background are common), review a sample first to learn the pattern, then check the rest on contact sheets and publish the verified false positives together with `notDocument`.
- Contact sheets and review copies are sensitive. Keep them out of the website folder, and delete them when the review is done, on the server and on the reviewer's computer.

## If something slipped through

Remove it in the site's event editor (removal is reversible and takes effect for everyone), tell the owner, and note it in `CONTENT-LOG.md` as `removed after publication` with the category. If the same kind of photo keeps slipping through, open an issue or pull request to improve the automatic check.

## Limits

No automatic check is complete. Document checks are separate. The optional [private worker](../../IMPORT.md#optional-local-privacy-check) can hold suspected exposure or intimate scenes. It is off on fresh installations. Ask the owner to check sensitive cases privately.
