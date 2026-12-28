# Mac import review · Card 150 · 28 December

Tested [146fa97](https://github.com/nixvvk/OurDays/commit/146fa97d6f27806a991254d07d87d3e358490af0) with fictional data. These are findings for steps 1–4. The three reproductions below used the app’s Swift models in a local harness. Window navigation was checked against the view code.

## 1. Pending names can appear unsent after Back

**Priority 1.** On an empty HTTP album, group two names and send them. Before approval, go Back to Connect and continue into Family again. The successful-send callback records the groups in the current Family view. Recreating that view changed the next action from Refresh to Send with the same model. Sending again replaces the pending list.

Keep the submitted groups with the import, scoped to the source and album. Clear them when changing destination. Test Back, replacement and partial approval together. Do not silently resend.

## 2. Include all can lead to a missing Send button

**Priority 2.** On an empty HTTP album, choose Include all on two undecided names. The model reported two undecided names, zero requests and the Send hint. The approval card offers Select all undecided names first. Send only appears after that extra step. With more than 40 requests, the limit also disables Send.

Point to the group choice when no names are ready and to the limit when the list is too long. Keep explicit approval before sending.

## 3. Videos only can ask for the same album twice

**Priority 2.** Connect, include two names, continue to Media and switch to Videos only. The model went from a connected album with two cards to no active album and zero cards. The next hint was Connect. This follows the existing media switch behavior. It does not show that saved credentials were deleted.

Check whether the same verified album can remain selected when changing media. Keep the existing photo reread and rule checks when switching back. Test an album without video support as well.

## Regression checks passed

- Library and Connect covered all five simulated Photos states, Stop followed by a late permission answer, repeated actions, bad code length and returning from Settings.
- Family covered 57 named cards, initials, aliases, Keep out, conflicting rules, partial approval and the request limit.
- Media covered photo-only, video restart, waiting for the album and keeping concurrent progress counts separate.
- Search stopped after eight saved answers out of twelve. The next check needed one more batch. It finished with the first match retained while Preview was open. Sending during a held request also passed.
- [Gallery](README.md) includes English and Ukrainian in light, dark and larger text.

## Device checks still open

Test real Photos prompts and iCloud delays on macOS 14. With keyboard and VoiceOver, follow the approval shortcut, return to its source row, review during a slow search, and use Escape to stop. Check duplicate names without crops, long Ukrainian names at minimum window width and a changed album while approval is pending. The automated accessibility inspection reached only native window controls.
