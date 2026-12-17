import AlbumCore
import Foundation
import CryptoKit

/// The first sender has already published thirty originals with different local IDs.
private actor TakeoutPeer {
    let discovery = Data(#"{"contract":2,"album":"Example","members":[{"id":"sky","kind":"person","name":"Sky","aliases":[]},{"id":"fern","kind":"person","name":"Fern","aliases":[]}],"albumId":"one","generation":2,"catalogRevision":8,"pageSize":2000,"updateModes":["names","exact"],"update":1}"#.utf8)
    let originals: Set<String>
    let fresh: Data
    var names = 0, imageCalls = 0, imageBytes = 0
    var sent = ""
    var proposed = Set<String>(), known = Set<String>()
    var approval: Data?

    init(_ pictures: [Data]) {
        originals = Set(pictures.prefix(30).map { SHA256.hash(data:$0).map { String(format:"%02x",$0) }.joined() })
        fresh = pictures[30]
    }

    func exchange(_ request: URLRequest) throws -> (Data,Int) {
        let path = request.url!.path
        if path == "/api/import/info" { return (discovery,200) }
        if path == "/api/uploads/status" {
            return (Data(#"{"enabled":true,"indexReady":true,"keepsOriginals":true,"maxFileBytes":40000000,"maxBatch":100,"formats":["jpeg"],"error":""}"#.utf8),200)
        }
        let bytes = request.httpBody ?? Data()
        if path.hasSuffix("/files") {
            imageCalls += 1
            imageBytes += bytes.count
            precondition(bytes == fresh)
            sent = request.value(forHTTPHeaderField:"X-Upload-Id")!
            return (Data("{}".utf8),202)
        }
        let body = bytes.isEmpty ? [:] : try JSONSerialization.jsonObject(with:bytes) as! Dict
        var result: Dict = ["ok":true]
        var status = 200
        switch path {
        case "/api/admin/login", "/api/admin/logout": break
        case "/api/admin/import/update/preview":
            precondition(body["source"] as? String == "google-takeout")
            let rows = body["photos"] as! [Dict]
            let results = rows.enumerated().map { i, row -> Dict in
                guard originals.contains(row["sha"] as! String) else { return ["index":i,"status":"unverified"] }
                proposed.insert(row["id"] as! String)
                let added = (row["members"] as! [String]).filter { $0 == "fern" }
                names += added.count
                return ["index":i,"status":"add","link":true,"ref":"ref-\(i)","members":added]
            }
            result = ["results":results,"token":"page"]
        case "/api/admin/import/update/apply":
            precondition((body["refs"] as! [String]).count == 30)
            if approval == nil {
                approval = bytes
                known = proposed
                throw TransferError.connection
            }
            precondition(approval == bytes)
            result = ["operation":body["operation"]!,"photos":30,"links":30,"names":names]
        case "/api/import/known":
            precondition(body["source"] as? String == "google-takeout")
            let rows = body["photos"] as! [Dict]
            result = ["known": rows.map { $0["id"] as! String }.filter(known.contains)]
        case "/api/import/batches":
            precondition(body["source"] as? String == "google-takeout")
            result = ["id":String(repeating:"a", count:32)]
            status = 201
        case let path where path.hasSuffix("/finish"):
            precondition((body["photos"] as! [Dict]).count == 1)
            known.insert(sent)
            result = ["added":1,"waiting":0,"alreadyInAlbum":0,"failed":0]
        default:
            precondition(request.httpMethod == "GET" && !sent.isEmpty)
            result = ["files":[["id":sent,"status":"ready"]]]
        }
        return try (JSONSerialization.data(withJSONObject:result),status)
    }
    func verify(_ added: Int) {
        precondition(imageCalls == added && imageBytes == added * fresh.count && names == added)
    }
}

func checkTakeoutRepeat(_ data: Data) async throws {
    let pictures = (0...30).map { data + Data([UInt8($0)]) }
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:false)
    defer { try? FileManager.default.removeItem(at:dir) }
    for added in 0...1 {
        let peer = TakeoutPeer(pictures)
        let info = try JSONDecoder().decode(AlbumInfo.self,from:peer.discovery)
        let address = "https://album.invalid"
        var parts = [URL]()
        for i in 0..<(30+added) {
            let path = "Year/picture-\(i).jpg"
            let people = i == 0 && added == 1 ? [["name":"Sky"],["name":"Fern"]] : [["name":"Sky"]]
            let meta = try JSONSerialization.data(withJSONObject:["people":people])
            for bytes in [sampleZip(path, pictures[i]),sampleZip(path+".json",meta)] {
                let url = dir.appendingPathComponent(String(format:"part%d-%03d.zip",added,parts.count+1))
                try bytes.write(to:url)
                parts.append(url)
            }
        }
        let store = try HistoryFile(package:parts[0],root:dir,takeout:true)
        var history = try store.load()
        try history.connect(address,album:info)
        try history.selectTakeoutZone(.current)
        let export = try TakeoutLibrary.read(.archives(parts.reversed()),history:history)
        for p in export.catalog.people {
            history.policy.rules[p.id] = .include
            history.policy.aliases[p.id] = p.name.lowercased()
        }
        try store.save(history)
        let shots = history.policy.plan(export.catalog).ready
        let review = try NameReview(address:address,album:info) { try await peer.exchange($0) }
        try await review.login(name:"Example",password:"fixture")
        let page = try await review.preview(shots,history:history,local:{ try export.image($0).bytes },verify:{})
        var check = TakeoutRepeat()
        let dispute = try JSONDecoder().decode(NameReview.Page.self, from:Data(#"{"results":[{"index":0,"status":"review"}],"token":"example"}"#.utf8))
        try check.record([shots[0]], page:dispute)
        precondition(check.disputed == [shots[0].id] && check.remaining(shots).isEmpty)
        try check.record(shots, page:page)
        precondition(check.matches.count == 30 && check.remaining(shots).count == added)
        if added == 1 {
            // Decline name/link changes, then lose the connection before sending the only new photo.
            // A restart reopens the full library and has no in-memory exact comparison.
            let offline = TakeoutPeer(pictures)
            let client = try AlbumClient(address) { try await offline.exchange($0) }
            let remaining = check.remaining(shots)
            // No batch ID exists yet if the service goes away at discovery.
            let disconnected = try AlbumClient(address) { _ in throw TransferError.connection }
            var early = Transfer(client:disconnected,store:store,history:history,read:{ _ in preconditionFailure() },update:{ _ in })
            early.pause = { _ in } // skip real backoff in the offline test
            do { _ = try await early.run(remaining,expected:info); preconditionFailure() } catch TransferError.connection {}
            let checkpoint = try store.load()
            precondition(checkpoint.pending == nil && checkpoint.unfinished)
            var replacement = checkpoint
            let other = TimeZone(secondsFromGMT:TimeZone.current.secondsFromGMT() == 0 ? 3600 : 0)!
            do {
                try replacement.selectTakeoutZone(other)
                preconditionFailure("Reopened with another time zone before batch creation")
            } catch TakeoutIssue.zone {}
            precondition(checkpoint.resumable(shots).map(\.id) == remaining.map(\.id))
            precondition(checkpoint.resumable(shots.filter { $0.id != remaining[0].id }).isEmpty)
            let cleared = try store.setAside(checkpoint)
            precondition(!cleared.unfinished && cleared.resumable(shots).count == shots.count)
            var stopped = Transfer(client:client,store:store,history:history,read:{ _ in throw TransferError.connection },update:{ _ in })
            do { _ = try await stopped.run(remaining,expected:info); preconditionFailure() } catch TransferError.connection {}
            let saved = try store.load()
            precondition(saved.pending != nil && saved.resumable(shots).map(\.id) == remaining.map(\.id))
            var resumed = Transfer(client:client,store:store,history:saved,read:{ shot in
                guard shot.id == remaining[0].id else {
                    print("Resume tried to upload a previously matched photo")
                    throw TransferError.changed
                }
                return try export.image(shot)
            },update:{ _ in })
            let resumedReport = try await resumed.run(shots,expected:info)
            let finished = try store.load()
            precondition(resumedReport.added == 1 && !finished.unfinished)
            do { _ = try store.setAside(saved); preconditionFailure() } catch TransferError.changed {}
            try store.save(history)
        }
        let refs = Set(page.results.compactMap(\.ref))
        do { _ = try await review.approve(refs,verify:{}); preconditionFailure() } catch TransferError.connection {}
        let receipt = try await review.retry(verify:{})
        precondition(receipt.links == 30 && receipt.names == added)
        await review.close()
        let client = try AlbumClient(address) { try await peer.exchange($0) }
        let comparison = try await LibraryComparison.check(shots,history:history,client:client)
        precondition(comparison.count(at:address) == 30)
        // Even a restart with no in-memory exact result must preflight the approved links.
        var transfer = Transfer(client:client,store:store,history:history,read:{ try export.image($0) },update:{ _ in })
        let report = try await transfer.run(shots,expected:info)
        precondition(report.already == 30 && report.added == added)
        await peer.verify(added)
    }
    print("Takeout replacement Mac, 30 verified matches, interrupted approval, zero repeat bytes, one name and one new file passed")
}
