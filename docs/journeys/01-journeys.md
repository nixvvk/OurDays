# Ten journeys through the same family album

[Decisions](README.md#decisions-for-the-review) · [Expected counts and sample inputs](05-household-test.md)

Read these as acceptance targets. All people and places belong to a fictional household extending the [Lantern Bay example](../../album/fixtures/lantern-bay-family.json). A and B are parents with administrator access. C and D send photos later. Those letters identify the sources in the test. The album starts with Ivy, Kit and their pet Pip on the family list.

## J1 · An empty album

A tries the demo, chooses a separate permanent album, sets its name and language and creates the first administrator. A can add family members, optional birth years and a home area for different years to help distinguish trips from days at home. A opens the album on a second device, verifies the destination and checks that viewers cannot reach private review. A restarts the service, restores a small backup in isolation and checks [readiness](02-import.md#before-a-large-import). A failed check is visible, even when the import can proceed.

## J2 · The first library spans twenty years

A grants access to the active Apple Photos library. The preview shows the date span, names, pets, unlabelled files, downloads and estimated transfer size. A keeps the default **Selected people**, maps two cards for Ivy to one profile and picks one card to keep out. A includes all years and approves the eligible set once. Six of ten inputs appear, including three distinct shots at the lookout and an ordinary beach picture. An excluded person, a local privacy flag and a hidden file keep three inputs on the device. A screenshot waits privately at the album. A can browse both ends of the timeline.

## J3 · A second library uses different names

B connects from a PC, chooses an extracted Takeout export and maps a different spelling of Ivy to Ivy. A shared original appears once. A crop waits for comparison because it might omit someone. B deliberately includes a home scene taken during the trip. It stays separate on the timeline. For this test B mistakenly creates a separate profile for “K” in Admin. Three new photos join the six, including two labelled K. B's exclusions and source choices stay local to B.

## J4 · Fix a name or combine two profiles

A and B notice that **Kit** and **K** show the same person. A signs in to Admin, compares examples, previews the overlap, combines the profiles and separately changes the display name to **Kit Lane**. For a single mistake A could correct one frame instead. One filter finds both sets on the phone and TV. Old references still resolve. A can undo and redo the change without rescanning. All nine photos stay in place and the operation transfers zero picture bytes. [Identity rules](03-people.md#repair-without-reimporting)

## J5 · Two more people contribute at once

C and D each choose a sender label or decline. D knows someone else called Kit and leaves one ambiguous file out. Both send the same picture at once. The album keeps one copy. Both receive accurate results even if a reply is lost. A repeat cannot silently add a disputed name. Six inputs produce three new photos, two matches and one local exception. The family sees twelve photos. Only Admin shows the recorded sender label. Neither sender can inspect the other's private holds.

## J6 · A box of scans with no names

A selects a folder and its subfolders, chooses **Include these photos and find people later** and confirms once after the app explains that the folder has no labels to check against Keep out. A supplies a year for a roll of scans and leaves an undated picture for later. Two unnamed appearances and a landscape take the total to fifteen. A renamed beach photo matches the album. The undated picture and a photographed paper need separate decisions. Neither appears under today's date.

## J7 · A photographer delivers a studio session

B downloads the permitted pictures, chooses **Add a folder**, selects just this shoot and checks its date before sending. Two filenames refer to the same original. One entry is a non-image. Three new pictures form one studio event, taking the total to eighteen. The album still works after the share expires.

## J8 · Give a familiar face a name after browsing

The family notices a recurring relative on TV. A signs in privately on a phone, starts from an unnamed group or a single face and creates a profile for Rowan. A reviews examples across years and removes a lookalike. After confirmation, Rowan's filter finds two scans and one studio photo. The album still has eighteen pictures. Future matches need confirmation. The family can stop without clearing a large queue. [Review rounds](03-people.md#learning-and-stopping)

## J9 · A friend sends the missing angle months later

The family gives the trip a title, chooses a cover, writes a note, marks a favourite and keeps a particular frame separate. C downloads a friend's pictures and adds the folder. One original already exists. A different expression and a picture of Rowan join the trip at finish. A fourth file stays private. The open TV and phone converge on twenty photos. The family's edits survive. No trip appears under the delivery date. The held photo stays out of covers and search.

## J10 · Same sender, new computer, no history

A reinstalls the app with no settings or receipts. The preview says **Not checked yet**. A verifies the destination and exclusions, signs in as an administrator and chooses **Check for changes**. Six photos match. Two lack Pip's name. A approves both additions and one new verified source link together. A second check finds no missing names. A can undo, then check and apply again. The total stays twenty through comparison, replay and Undo. No image route receives a call. A can use a separate ordinary import for new photos. [Replacement computer test](05-household-test.md#returning-with-no-history)
