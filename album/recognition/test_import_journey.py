"""Cross the import, face review and publication boundaries with fake evidence."""

import io
import json
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("optional recognition dependencies")

import test_admin
from hosting.shared_edits import opened
from .plan import plan


class ImportJourneyTests(test_admin.AdminBase):
    uploads = True

    def test_recognition_across_named_and_partly_named_imports(self):
        """Exercise the real planner and admin review using just fictional face vectors."""
        self.server.uploads.available = True
        from hosting import people_input, people_live, people_generation as gen, screening
        from hosting.people_worker import Reader, VERSION
        from test_uploads import photo_at

        self.login()
        admin = self.server.admin
        store = self.server.uploads

        class Screen:
            def check(self, path):
                return screening.admission(self.values)

            def close(self):
                pass

        # The document cases come from the synthetic score table, independent of host OCR.
        store.ocr_function = lambda path: {"suspected": False, "reason": ""}
        store.screening = screen = Screen()
        drawings = {}
        vectors = np.eye(128, dtype=np.float32)

        def batch(name, rows):
            ident = store.create_import({"source": "photo-folder", "library": name})["id"]
            manifest = []
            keys = []
            for i, (member, vector, scores) in enumerate(rows):
                screen.values = {**dict.fromkeys(screening.FIELDS, 0.0), **scores}
                n = len(drawings) + 1
                data = photo_at(n * 9, f"{2018 + n // 12}-{n % 12 + 1:02d}-10T12:00:00")
                key = (
                    "upload-"
                    + store.receive(ident, str(i), "test.jpg", io.BytesIO(data), len(data))["id"]
                )
                test_admin.checked(store, ident)
                manifest.append(
                    dict(id=str(i), members=[member] if member else [], recognize=not member)
                )
                drawings[key] = vector
                keys.append(key)
            store.import_finish(ident, dict(photos=manifest))
            return keys

        members = ("anna", "ben")
        labelled = batch(
            "First",
            [(member, vectors[i], {}) for i, member in enumerate(members) for _ in range(3)],
        )
        self.assertTrue(set(labelled) <= admin.album_index().keys())
        reader = Reader(admin.store.db, self.root / "python", self.root / "models")
        live = people_live.Live(admin, reader)

        def refresh():
            source = people_input.snapshot(admin, include_pending=True)
            readings = {}
            encoded = []
            for key, (_, stamp) in source.files.items():
                rows = []
                if key in drawings:
                    rows = [
                        dict(
                            x=0.5,
                            y=0.5,
                            width=0.28,
                            height=0.32,
                            size=0.28,
                            usable=True,
                            strong=True,
                            vector=drawings[key],
                        )
                    ]
                readings[key] = rows
                saved = [dict(r, vector=r["vector"].astype("<f4").tobytes().hex()) for r in rows]
                encoded.append((key, stamp, VERSION, json.dumps(saved), 480, 320))
            reader.save(encoded)
            result = plan(source.data, readings, dict.fromkeys(readings, (480, 320)))
            with opened(admin.store.db) as db:
                generation = gen.prepare(
                    admin.store.db, reader.path, source, result, gen.revision(db)
                )
                generation(db)
                # This fixture ran the face planner directly for the whole import. Finish its queued work too.
                db.execute("""UPDATE processing_job SET state='done',cursor=total
                              WHERE kind='index-new' AND module='faces' AND state='queued'""")
            gen.activate(admin.people)
            return generation, {row["photo"]: row["suggestion"] for row in result["faces"]}

        def confirm(state, ids):
            post = {k: state[k] for k in ("revision", "view", "person", "offset")}
            post.update(
                action="confirm", member=state["card"]["member"], faces=ids, batch=state["undo"]
            )
            status, data = self.request("/api/admin/people/decide", post)
            self.assertEqual(status, 200, data)

        refresh()
        for member in members:
            state = admin.people.state(person=member)
            confirm(state, [face["id"] for face in state["card"]["faces"]])
            refresh()
        later = []
        for i, name in enumerate(("Second", "Third", "Fourth")):
            rows = [
                ("", vectors[i % 2], {}),
                ("", vectors[3 + i], {}),
                ("", vectors[0], dict(paper=0.94)),
                ("", vectors[0], dict(FEMALE_BREAST_EXPOSED=0.8)),
            ]
            if i:
                rows.append(("ben", vectors[1], {}))
            known, unfamiliar, document, private, *named = batch(name, rows)
            self.assertTrue(set(named) <= admin.album_index().keys())
            later.extend([known, unfamiliar])
            generation, suggestions = refresh()
            self.assertEqual(suggestions[known], dict(person=members[i % 2], strength="sure"))
            self.assertIsNone(suggestions[unfamiliar])
            # Held photos are read for the names on their cards. Confirm people never gets them.
            self.assertTrue({document, private} <= suggestions.keys())
            self.assertFalse({document, private}.intersection(people_input.awaiting(admin)))
            self.assertFalse({document, private}.intersection(admin.album_index()))
            self.assertFalse(set(later).intersection(admin.album_index()))
            with opened(admin.store.db) as db:
                self.assertFalse(live.place_imports(db, generation.revision, generation.token))
        state = admin.people.state(person="anna")
        item = next(f for f in state["card"]["faces"] if f.get("awaitPeople"))
        key = admin.people.frames[int(item["id"])][0]
        self.assertIn(key, later[::2])
        confirm(state, [item["id"]])
        generation, _ = refresh()
        # A concurrent series commit changes the log and makes placement defer to the
        # next poll. Keep this one-shot assertion on a stable snapshot, as the worker
        # holds the same lock when committing its results.
        with admin.import_review_lock, opened(admin.store.db) as db:
            self.assertTrue(live.place_imports(db, generation.revision, generation.token))
        self.assertEqual(set(later).intersection(admin.album_index()), {key})
