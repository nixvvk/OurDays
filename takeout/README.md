# Offline Takeout reader

Import `readTakeout` from `./reader.mjs` in the folder picker. Pass an array of relative path strings or File objects, and a Map from relative JSON file path to its UTF-8 text. Alternatively pass `{path, text}` objects. For File objects prefer `webkitRelativePath`. Supply JSON only from the same user-selected directory. Never send these files to another service.

The function returns one record per picture, retaining its relative path, album folder, folder path, ISO timestamp from photoTakenTime, location, people labels and sidecar path. Handle missing, invalid and ambiguous status values separately. It never uses the export time for capture time. A zero pair is treated as unknown. Album folder names and people labels are untrusted text.

Use `node takeout/test.mjs` for the synthetic examples. Folder-page integration and a comparison with an owner-supplied real export listing are separate checks. No real listing belongs in Git.
