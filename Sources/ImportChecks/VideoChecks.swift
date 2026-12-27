import AlbumCore
import Foundation
import CryptoKit

actor VideoAlbum {
    let batch = String(repeating: "a", count: 32)
    let video = String(repeating: "b", count: 32)
    var id = ""
    var received = Data()
    var attempts = 0
    var polls = 0
    var started = 0
    var space = 0
    var full = false
    var digest = ""
    func setSpace(_ bytes: Int) { space = bytes }
    func check(_ expected: Data) {
        precondition(received == expected && started == 1 && attempts == 5 && polls == 601)
    }

    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        let path = request.url!.path
        func reply(_ fields: [String:Any], _ code: Int = 200) throws -> (Data, Int) {
            (try JSONSerialization.data(withJSONObject: fields), code)
        }
        func body() throws -> [String:Any] {
            try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:Any]
        }
        switch path {
        case "/api/import/info":
            return try reply(["contract":2, "album":"Example", "members":[], "knownDetails":true,
                "video":["version":1,"formats":["mov","mp4"],"chunkBytes":4,"maxBatch":1,"freeBytes":space,"maxBytes":1024]])
        case "/api/import/known":
            let rows = try body()["photos"] as! [[String:String]]
            let ids = Set(rows.map { $0["id"]! })
            precondition(!ids.contains("outside"))
            return try reply(["known":ids.contains("known") ? ["known"] : [],
                              "older":ids.contains("edited") ? ["edited"] : [],
                              "refused":ids.contains("bad") ? [["id":"bad","reason":"format"]] : []])
        case "/api/import/batches":
            let spec = try body()
            precondition(spec["media"] as? String == "video" && spec["minimumMembers"] == nil)
            precondition(spec["keepOut"] == nil && spec["keepOutOthers"] == nil)      // this album does not know them
            started += 1
            return try reply(["id":batch],201)
        case "/api/import/batches/\(batch)/videos":
            let spec = try body()
            precondition(spec["name"] as? String == "clip.mp4")
            let client = spec["client"] as! String
            precondition(id.isEmpty || id == client)
            id = client
            digest = spec["sha256"] as! String
            return try reply(["video":video,"state":full ? "received" : "receiving","offset":received.count],201)
        case "/api/import/batches/\(batch)/videos/\(video)/bytes":
            attempts += 1
            let bytes = request.httpBody!
            let range = request.value(forHTTPHeaderField:"Content-Range")!
            if attempts == 2 {
                precondition(range == "bytes 0-3/10")
                return try reply(["code":"offset","offset":4],409)
            }
            if attempts == 3 { return try reply(["code":"space","error":"Full"],400) }
            precondition(bytes.count <= 4 && range == "bytes \(received.count)-\(received.count+bytes.count-1)/10")
            received.append(bytes)
            if attempts == 1 { throw TransferError.connection }
            full = received.count == 10
            return try reply(["offset":received.count,"state":full ? "received" : "receiving"],202)
        case "/api/uploads/batches/\(batch)":
            precondition(full && SHA256.hash(data:received).map { String(format:"%02x",$0) }.joined() == digest)
            polls += 1
            return try reply(["files":[["id":id,"status":polls > 600 ? "ready" : "processing"]]])
        case "/api/import/batches/\(batch)/finish":
            let rows = try body()["photos"] as! [[String:Any]]
            precondition(rows.count == 1 && rows[0]["id"] as? String == id && rows[0]["recognize"] as? Bool == true)
            return try reply(["added":0,"waiting":1,"failed":0,"alreadyInAlbum":0])
        default: fatalError("unexpected video route")
        }
    }
}

/// Notes how a batch of a video is opened, and takes nothing.
private actor KeepOutAlbum {
    var opened = [[String:Any]]()
    var last: String { opened.last.map { "\($0["keepOut"] as? [String] ?? ["none"]) \($0["keepOutOthers"] as? Bool ?? false)" } ?? "" }
    var count: Int { opened.count }
    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        func reply(_ fields: [String:Any], _ code: Int = 200) throws -> (Data, Int) { (try JSONSerialization.data(withJSONObject: fields), code) }
        switch request.url!.path {
        case "/api/import/info":
            let members = [("ivy","Ivy","person"),("ben","Ben","person"),("rex","Rex","pet")].map { ["id":$0.0,"name":$0.1,"kind":$0.2,"aliases":[String]()] as [String:Any] }
            return try reply(["contract":2,"album":"Example","members":members,"knownDetails":true,
                "video":["version":1,"formats":["mov","mp4"],"chunkBytes":4,"maxBatch":1,"freeBytes":1024,"maxBytes":1024,"keepOut":true]])
        case "/api/import/known": return try reply(["known":[],"older":[],"refused":[]])
        case "/api/import/batches":
            opened.append(try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:Any])
            return try reply(["id":String(repeating:"c",count:32)],201)
        default: return try reply(["code":"space","error":"Full"],400)
        }
    }
}

/// The album hears whom to rule out before it adds a video by itself.
private func checkKeptOut(_ root: URL) async throws {
    let store = try HistoryFile(package:root,root:root), server = KeepOutAlbum()
    let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
    let album = try await client.info()
    let people = [Person(id:"A",name:"Ivy"),Person(id:"B",name:"Ben"),Person(id:"C",name:"Neighbour"),Person(id:"D",name:"Dog",pet:true)]
    var history = try store.load()
    try history.connect(client.address.url.absoluteString,album:album)
    history.policy.media = .videos
    let day = Date(timeIntervalSince1970:1600000000)
    func opens(_ id: String, _ rules: [String:Rule], _ aliases: [String:String]) async throws -> String {
        let clip = Clip(id:id,revision:day,taken:day,seconds:10,bytes:1,cloud:false,location:nil,format:"mp4")
        history.policy.rules = rules
        history.policy.aliases = aliases
        try store.save(history)
        do {
            _ = try await VideoTransfer(client:client,store:store,expected:album,people:people,update:{ _ in })
                .run([clip],history:history,progress:TransferProgress(),validate:{ _ in },export:{ _,url in try Data([1]).write(to:url) })
        } catch TransferError.server {}
        return await server.last
    }
    let cases: [([String:Rule],[String:String],String)] = [
        ([:],[:],"[\"none\"] false"),                                         // nobody was asked: the album asks
        (["A":.include],["A":"ivy"],"[] false"),
        (["A":.include,"B":.exclude],["A":"ivy","B":"ben"],"[\"ben\"] false"),
        (["A":.include,"B":.exclude],["A":"ivy"],"[\"ben\"] true"),           // only the same name: it can be another Ben
        (["A":.include,"C":.exclude],["A":"ivy"],"[] true"),
        (["A":.include,"gone":.exclude],["A":"ivy"],"[] true"),               // no longer in the library
        (["A":.include,"D":.exclude],["A":"ivy"],"[] false")]                 // a dog is not looked for
    for (number,(rules,aliases,expected)) in cases.enumerated() {
        let said = try await opens("clip\(number)",rules,aliases)
        precondition(said == expected,"\(rules): \(said)")
    }
    // An interrupted video goes on in its batch, but not after somebody was kept out: the album knows only the old list there.
    let all = await server.count
    precondition(all == cases.count)
    _ = try await opens("clip1",cases[1].0,cases[1].1)
    let resumed = await server.count
    let changed = try await opens("clip1",cases[2].0,cases[2].1), opened = await server.count
    precondition(resumed == all && changed == cases[2].2 && opened == all + 1)
}

private actor MeasuredClips {
    var ids = Set<String>()
    func add(_ more: [String]) { ids.formUnion(more) }
}

func checkVideos() async throws {
    let kept = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: kept, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: kept) }
    try await checkKeptOut(kept)
    let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: temp) }
    let store = try HistoryFile(package:temp,root:temp)
    var saved = try store.load()
    precondition(saved.policy.media == .both)
    let server = VideoAlbum()
    let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
    let album = try await client.info()
    try saved.connect(client.address.url.absoluteString, album:album)
    saved.policy.media = .videos
    let day = Calendar.current.startOfDay(for: Date(timeIntervalSince1970: 1600000000))
    saved.policy.startDate = day
    saved.policy.endDate = day
    try store.save(saved)
    let items = ["known","edited","bad","long","cloud","outside","new","old.avi","older.avi","phone.3gp"].map { (id: String) -> Clip in
        let format = id.contains(".") ? (id as NSString).pathExtension : "mp4"
        let taken = day.addingTimeInterval(id == "outside" ? 100000 : 60)
        return Clip(id:id,revision:day,taken:taken,seconds:id == "long" ? 601 : 600,bytes:10,
                    cloud:id == "cloud",location:nil,format:format)
    }
    // Photos is slow to say how large a video is, so it is asked only about those that would go.
    let measured = MeasuredClips()
    let preview = try await VideoPreview.check(items,history:saved,album:album,client:client,network:false) { clips in
        await measured.add(clips.map(\.sourceID))
        return clips.map { $0.measured(bytes: 10, cloud: $0.sourceID == "cloud") }
    }
    let asked = await measured.ids
    precondition(asked.isDisjoint(with: ["known","edited","bad","long","outside"]) && asked.contains("new"))
    precondition(preview.known == 2 && preview.refused == 1 && preview.long == 1 && preview.unavailable == 1)
    precondition(preview.ready.map(\.sourceID) == ["new"] && preview.otherFormats == ["avi":2,"3gp":1])
    let started = await server.started
    precondition(started == 0)
    let bytes = Data(0..<10)
    var transfer = VideoTransfer(client:client,store:store,expected:album,update:{ _ in })
    transfer.pause = { delay in precondition(delay == .seconds(5)) }
    for pass in 0...1 {
        do {
            _ = try await transfer.run(preview.ready,history:saved,progress:TransferProgress(),validate:{ _ in },
                export:{ _, url in precondition(pass == 0); try bytes.write(to:url) })
            preconditionFailure("Must pause on a full disk")
        } catch TransferError.server {
            await server.setSpace(1024)
        }
    }
    var restarted = VideoTransfer(client:client,store:store,expected:album,update:{ _ in })
    restarted.pause = { delay in precondition(delay == .seconds(2)) }
    let result = try await restarted.run(preview.ready,history:store.load(),progress:TransferProgress(),
        validate:{ _ in },export:{ _,_ in preconditionFailure("Must resume from saved export") })
    let history = try store.load()
    precondition(result.waiting == 1 && history.policy.media == .videos && history.videoResults?["new"]?.result == .waiting)
    await server.check(bytes)
    try await checkVideoQueue(store, temp, day)
    print("Video preview, dates, known details, full disk, lost reply, offset, restart and waiting receipt passed")
}

import AVFoundation

// A solid colour, no Photos permission or external encoder.
func sampleMovie(_ url: URL, seconds: Int64 = 1, camera: String? = nil) async throws {
    let writer = try AVAssetWriter(outputURL: url, fileType: .mov)
    if let camera {
        let item = AVMutableMetadataItem()
        item.identifier = .quickTimeMetadataCreationDate
        item.dataType = kCMMetadataBaseDataType_UTF8 as String
        item.value = camera as NSString
        writer.metadata = [item]
    }
    let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
        AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: 64, AVVideoHeightKey: 64
    ])
    let adapter = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: nil)
    writer.add(input)
    guard writer.startWriting() else { throw writer.error ?? ImportProblem.unavailable }
    writer.startSession(atSourceTime: .zero)
    var pixel: CVPixelBuffer?
    guard CVPixelBufferCreate(nil,64,64,kCVPixelFormatType_32BGRA,nil,&pixel) == kCVReturnSuccess, let pixel
    else { throw ImportProblem.unavailable }
    CVPixelBufferLockBaseAddress(pixel, [])
    memset(CVPixelBufferGetBaseAddress(pixel), 128, CVPixelBufferGetDataSize(pixel))
    CVPixelBufferUnlockBaseAddress(pixel, [])
    guard adapter.append(pixel,withPresentationTime:.zero) else { throw ImportProblem.unavailable }
    writer.endSession(atSourceTime: CMTime(value:seconds,timescale:1))
    input.markAsFinished()
    await writer.finishWriting()
    guard writer.status == .completed else { throw writer.error ?? ImportProblem.unavailable }
}

func checkFileVideos() async throws {
    let fm = FileManager.default
    let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let folder = base.appendingPathComponent("Google Photos")
    try fm.createDirectory(at:folder,withIntermediateDirectories:true)
    defer { try? fm.removeItem(at:base) }
    let movie = folder.appendingPathComponent("sample.mov")
    try await sampleMovie(movie)
    let store = try HistoryFile(package:folder,root:base,takeout:true)
    let history = try store.load()
    let json = movie.appendingPathExtension("json")
    let metadata = Data(#"{"title":"sample.mov"}"#.utf8)
    try metadata.write(to:json)
    let local = try await FileVideos.scan(.folder(folder),history:history)
    precondition(local.clips.count == 1 && local.clips[0].seconds == 1)
    let validated = try await FileVideos.scan(.folder(folder),history:history,verifying:local)
    precondition(validated.clips == local.clips)
    let copy = base.appendingPathComponent("copy.mov")
    try local.export(local.clips[0],to:copy)
    precondition(fm.contentsEqual(atPath:movie.path,andPath:copy.path))
    for flag in ["archived","trashed"] {
        try JSONSerialization.data(withJSONObject:["title":"sample.mov",flag:true]).write(to:json)
        do {
            _ = try await FileVideos.scan(.folder(folder),history:history,verifying:local)
            preconditionFailure("Changed sidecar must invalidate preview")
        } catch ImportProblem.changed {}
        let hidden = try await FileVideos.scan(.folder(folder),history:history)
        precondition(hidden.clips.isEmpty)
    }
    try metadata.write(to:json)
    try Data().write(to:folder.appendingPathComponent("sample.HEIC"))
    let live = try await FileVideos.scan(.folder(folder),history:history)
    precondition(live.clips.isEmpty)
    // A camera can give a photo and a long video the same number. That video is one of its own.
    let camera = base.appendingPathComponent("Camera")
    try fm.createDirectory(at:camera,withIntermediateDirectories:true)
    try await sampleMovie(camera.appendingPathComponent("IMG_0012.MOV"),seconds:11)
    try Data().write(to:camera.appendingPathComponent("IMG_0012.JPG"))
    let numbered = try HistoryFile(package:camera,root:base,photoFolder:true).load()
    let long = try await FileVideos.scan(.photos(camera),history:numbered)
    precondition(long.clips.count == 1 && long.clips[0].seconds == 11 && long.clips[0].app == nil)
    // The same film a second time, with the name that WhatsApp gave it: one video, and it is from WhatsApp.
    try fm.copyItem(at:camera.appendingPathComponent("IMG_0012.MOV"),to:camera.appendingPathComponent("VID-20260101-WA0001.MOV"))
    let chat = try await FileVideos.scan(.photos(camera),history:numbered)
    precondition(chat.clips.count == 1 && chat.clips[0].app == "WhatsApp")
    let plain = try HistoryFile(package:folder,root:base,photoFolder:true).load()
    let paired = try await FileVideos.scan(.photos(folder),history:plain)
    precondition(paired.clips.isEmpty)
    try await checkVideosLeftOut(base,movie,metadata,history)
    let parts = ["part-001.zip","part-002.zip","part-003.zip"].map { base.appendingPathComponent($0) }
    let prefix = "Takeout/Google Photos/sample"
    try sampleZip(prefix+".mov",Data(contentsOf:movie)).write(to:parts[0])
    try sampleZip(prefix+".mov.json",metadata).write(to:parts[1])
    try sampleZip(prefix+".jpg",Data([1])).write(to:parts[2])
    let zip = try await FileVideos.scan(.archives(Array(parts.prefix(2))),history:history)
    precondition(zip.clips == local.clips)
    let multipart = try await FileVideos.scan(.archives(parts),history:history)
    precondition(multipart.clips.isEmpty)
    print("Generated movie, folder, archive, trash and cross-part Live Photo exclusions passed")
}

/// A video that is left out is counted, and one that only seems to be missing is not.
private func checkVideosLeftOut(_ base: URL, _ movie: URL, _ metadata: Data, _ history: History) async throws {
    let fm = FileManager.default
    let folder = base.appendingPathComponent("Left out/Google Photos"), album = folder.appendingPathComponent("Seaside")
    try fm.createDirectory(at:album,withIntermediateDirectories:true)
    func put(_ name: String, _ bytes: Data, details: Bool) throws {
        try bytes.write(to:folder.appendingPathComponent(name))
        if details { try JSONSerialization.data(withJSONObject:["title":(name as NSString).lastPathComponent]).write(to:folder.appendingPathComponent(name+".json")) }
    }
    let film = try Data(contentsOf:movie)
    try put("sample.mov",film,details:true)
    try put("Seaside/sample.mov",film,details:false)        // a copy in an album folder
    try put("moving.mp4",film,details:false)                // the moving part of a Live Photo
    try put("moving.heic",Data([1]),details:true)
    let source = TakeoutSource.folder(folder)
    let whole = try await FileVideos.scan(source,history:history)
    precondition(whole.clips.count == 1 && whole.withoutDetails == 0 && whole.unreadable == 0)
    try put("walk.mp4",film,details:false)
    try put("Seaside/walk.mp4",film,details:false)          // the same one twice
    try put("broken.mp4",Data("no film".utf8),details:true)
    try put("empty.mp4",Data(),details:true)
    let some = try await FileVideos.scan(source,history:history)
    precondition(some.clips == whole.clips && some.withoutDetails == 1 && some.unreadable == 2)
    // The bytes of an archived video keep out its copies. When they cannot be read, nothing is sent.
    try JSONSerialization.data(withJSONObject:["title":"empty.mp4","archived":true]).write(to:folder.appendingPathComponent("empty.mp4.json"))
    do {
        _ = try await FileVideos.scan(source,history:history)
        preconditionFailure("An archived video that cannot be read must stop the scan")
    } catch ImportProblem.unavailable {}
    let zip = base.appendingPathComponent("left-out.zip")
    try sampleZip("Takeout/Google Photos/walk.mov",film).write(to:zip)
    let packed = try await FileVideos.scan(.archives([zip]),history:history)
    precondition(packed.clips.isEmpty && packed.withoutDetails == 1)
    try await checkOtherFormats(base,film,history)
}

/// Videos in a format that the album does not take are counted, never read, and change nothing for the others.
private func checkOtherFormats(_ base: URL, _ film: Data, _ history: History) async throws {
    let folder = base.appendingPathComponent("Old films/Google Photos"), album = folder.appendingPathComponent("Seaside")
    try FileManager.default.createDirectory(at:album,withIntermediateDirectories:true)
    func put(_ name: String, _ bytes: Data = Data("old film".utf8), _ details: [String:Any]? = nil) throws {
        try bytes.write(to:folder.appendingPathComponent(name))
        if let details { try JSONSerialization.data(withJSONObject:details).write(to:folder.appendingPathComponent(name+".json")) }
    }
    try put("sample.mov",film,["title":"sample.mov"])
    let source = TakeoutSource.folder(folder), before = try await FileVideos.scan(source,history:history)
    precondition(before.clips.count == 1 && before.otherFormats.isEmpty)
    try put("sample.avi",Data("another".utf8),["title":"sample.avi"])
    try put("beach.AVI")
    try put("Seaside/beach.AVI")                            // the same one twice
    try put("phone.3gp")
    try put("trash.mkv",Data("no".utf8),["title":"trash.mkv","trashed":true])
    try put("empty.wmv",Data())
    let after = try await FileVideos.scan(source,history:history)
    precondition(after.clips == before.clips && after.withoutDetails == 0 && after.unreadable == 0)
    precondition(after.otherFormats == ["avi":2,"3gp":1])
    try put("beach.AVI",Data("changed".utf8))
    _ = try await FileVideos.scan(source,history:history,verifying:after)       // it is never sent, so it stops nothing
    // The same name in two parts would stop the import for a video that is sent.
    let parts = ["films-001.zip","films-002.zip"].map { base.appendingPathComponent($0) }
    for part in parts { try sampleZip("Takeout/Google Photos/beach.avi",Data("old film".utf8)).write(to:part) }
    let packed = try await FileVideos.scan(.archives(parts),history:history)
    precondition(packed.clips.isEmpty && packed.otherFormats == ["avi":1])
}

private actor QueueAlbum {
    var clients = Set<String>()
    var queued = [String:String]()
    var run: String?
    var sealed = false
    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        let path = request.url!.path
        let body = try request.httpBody.map { try JSONSerialization.jsonObject(with:$0) as! [String:Any] } ?? [:]
        func reply(_ fields: [String:Any], _ code: Int = 200) throws -> (Data, Int) {
            (try JSONSerialization.data(withJSONObject:fields),code)
        }
        let batch = request.url!.deletingLastPathComponent().lastPathComponent
        switch path {
        case "/api/import/info":
            return try reply(["contract":2,"album":"Example","members":[],"backgroundImport":true,"knownDetails":true,
                "video":["version":1,"formats":["mov","mp4"],"chunkBytes":4,"maxBatch":1,"freeBytes":1024,"maxBytes":1024]])
        case "/api/import/known": return try reply(["known":[],"older":[],"refused":[]])
        case "/api/import/batches": return try reply(["id":String(format:"%032x",clients.count+1)],201)
        case "/api/import/batches/\(batch)/videos":
            precondition(clients.insert(body["client"] as! String).inserted)
            if clients.count < 3 { return try reply(["code":"space","error":"Full"],400) }
            if clients.count == 5 { return try reply(["code":"size"],400) }
            return try reply(["video":batch,"state":"received","offset":10],201)
        case "/api/import/batches/\(batch)/queue":
            let rows = body["photos"] as! [[String:Any]]
            let client = rows[0]["id"] as! String
            precondition(rows.count == 1 && clients.contains(client) && rows[0]["recognize"] as? Bool == true)
            let identifier = body["run"] as! String
            precondition(run == nil || run == identifier)
            run = identifier
            queued[batch] = client
            return try reply(["accepted":1],202)
        case "/api/import/runs/status":
            precondition(queued.count == 2 && body["seal"] as? Int == 2 && body["run"] as? String == run)
            sealed = true
            return try reply(["state":"complete","total":2,"checked":2,"added":1,"alreadyInAlbum":0,
                              "waiting":1,"failed":0,"blocked":0])
        default:
            precondition(sealed && path.hasPrefix("/api/uploads/batches/"))
            let key = request.url!.lastPathComponent
            return try reply(["files":[["id":queued[key]!,"status":key.hasSuffix("3") ? "published" : "document"]]])
        }
    }
}

private func checkVideoQueue(_ store: HistoryFile, _ root: URL, _ day: Date) async throws {
    let server = QueueAlbum()
    let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
    let album = try await client.info()
    let transfer = VideoTransfer(client:client,store:store,expected:album,update:{ _ in })
    var clips = ["one","two","large","edited meanwhile"].map {
        Clip(id:$0,revision:day,taken:day,seconds:10,bytes:10,cloud:false,location:nil,format:"mp4")
    }
    let fm = FileManager.default
    func files(_ name: String) -> [URL] {
        fm.enumerator(at:root,includingPropertiesForKeys:nil)!.compactMap { item in
            guard let url = item as? URL, url.lastPathComponent == name else { return nil }
            return url
        }
    }
    // An export nobody came back for goes after a week. A fresh one, and anything with another name, stays.
    let parts = root.appendingPathComponent("OurDays")
    let old = parts.appendingPathComponent("video-" + String(repeating:"a",count:64))
    let fresh = parts.appendingPathComponent("video-" + String(repeating:"b",count:64))
    let other = parts.appendingPathComponent("video-notes")
    for folder in [old,fresh,other] {
        try fm.createDirectory(at:folder,withIntermediateDirectories:true)
        let file = folder.appendingPathComponent("clip.mov")
        try Data([1]).write(to:file)
        if folder != fresh { try fm.setAttributes([.modificationDate:Date(timeIntervalSinceNow:-8*86400)],ofItemAtPath:file.path) }
    }
    for pass in 0...3 {
        // The third pass stops when the album has the first video. That one is then edited in Photos, and the import still goes on.
        if pass == 3 { clips[0] = Clip(id:"one",revision:day.addingTimeInterval(60),taken:day,seconds:10,bytes:10,cloud:false,location:nil,format:"mp4") }
        do {
            let result = try await transfer.run(clips,history:store.load(),progress:TransferProgress(),
                validate:{ clip in
                    if pass == 2, clip.sourceID == "two" { throw ImportProblem.changed }
                    if clip.sourceID == "edited meanwhile" { throw ImportProblem.itemChanged }      // only this one waits
                },
                export:{ _,url in try Data(repeating:UInt8(pass),count:10).write(to:url) })
            let history = try store.load()
            precondition(pass == 3 && result.added == 1 && result.waiting == 1 && result.failed == 1 && result.unavailable == 1 && result.edited == 1)
            precondition(history.videoResults?["one"]?.result == .confirmed && history.videoResults?["two"]?.result == .waiting)
            precondition(files("checkpoint.json").isEmpty && files("clip.mp4").isEmpty)
        } catch ImportProblem.changed {
            precondition(pass == 2)
        } catch TransferError.server {
            let copies = files("clip.mp4")
            precondition(pass < 2 && copies.count == 1)
            if pass == 0 { try fm.removeItem(at:copies[0]) }
            else { try Data(repeating:9,count:10).write(to:copies[0]) }
        }
    }
    precondition(!fm.fileExists(atPath:old.path) && fm.fileExists(atPath:fresh.path) && fm.fileExists(atPath:other.path))
    for folder in [fresh,other] { try fm.removeItem(at:folder) }
    print("Video queue, receipts, missing and corrupt exports, and size rejection passed")
}
