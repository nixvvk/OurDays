# Preview 3 release checklist

**Feature freeze.** Until a reviewed Preview 3 commit is tagged, accept fixes, installation and recovery work, checks, accessibility, accurate instructions and the planned event title preview and undo. Also accept every item on the maintainer's list of release problems, found while using the album at home, whether the item is a defect or a change to how something works. Defer other new features, automated face assignments and bulk changes to old event names. Public downloads continue to refer to the existing release until a replacement is verified.

For each release candidate, record its full revision and the systems checked. Use synthetic data for public evidence. Keep household backups, reports, traces, secrets, devices and screenshots private. An unchecked item is unverified. A passing build alone does not close a device test.

## Before inviting an outside family

- [ ] **Recover.** Restore a complete off-server backup to an isolated second machine. Compare photo, event, stack, People decision, administrator and birthday counts. Verify private configuration, access and a sample original locally.
- [ ] **Install.** Start clean on macOS and Linux or Windows using only the public guide. Include someone who did not build the product. Document any missing prerequisite and repeat from scratch.
- [ ] **Package.** Build both importers from the same signed-off tag, publish checksums and describe signing accurately. Run Windows on a physical PC. Interrupt a Mac import of at least 1,000 pictures, resume and reconcile the result with no loss or duplication.
- [ ] **Update and roll back.** Install a tag, add fictional events, upload files, make private admin decisions, update, compare, then return to the last good revision and compare again. Preserve incompatible databases intact.
- [ ] **Explain limits.** Publish a single list of known limits linked from the repository, website and admin. Verify optional recognition and sensitive-image screening are off on fresh installations and remain protected if enabled.
- [ ] **Fix what the maintainer found.** Close every item on the maintainer's list of release problems, each as its own reviewed pull request, and have the maintainer confirm each one on the household album. The list is kept privately because it may describe real photos. A pull request describes its item in general words with fictional examples.
- [ ] **Observe.** Complete seven days of reviewed main revisions on the maintainer's household album with no data-impacting defect. Restart the observation period if a data fix is needed.

## Release discipline

One reviewable change per pull request. Run platform checks and a private data scan before publishing changes. Use only a separate synthetic test instance for branches. A maintainer merges reviewed work first. The installation owner approves production updates separately. Record the deployed revision, active helper versions, backup verification and rollback path privately. Do not equate a merge with a deployment.

Keep compatibility with the current public importer until a new contract is reviewed. Rehearse a complete journey through import, the album, admin and TV. Verify every required service file, both languages, offline models and third-party notices. Include the release notes, known limitations, feedback route and privacy-safe diagnostics before inviting testers.
