# A weekend at Lantern Bay

Run `node demo/weekend.mjs build-weekend` with a fresh output directory, or import `draw`, `members` and `photos` from the module in a Node test. Run `node demo/test.mjs` to check the fixture. No dependencies or network access.

The nine drawn PNGs accompany a fictional timeline in `weekend.json`. Use the metadata from the timeline for capture times and locations. The drawings have no embedded metadata. Both locations are fictional. The event, series and late fields are expected outcomes for tests, never clues to send to an album.

Load each camera separately, leaving the late frame out. Keep the two home days on the weekend separate from the trip. Expand the three frames at the lookout. Edit a title, cover and note, then add the last frame from the second camera and check that those choices survive. A service or demo UI can use these inputs without opening a photo library.
