import AlbumCore
import Foundation

/// An album that keeps what the app says about a video, and then does not want it.
private actor OldAlbum {
    let video: [String:Any]
    var said = [[String:Any]]()
    init(_ formats: [String], fileTime: Bool) {
        var video: [String:Any] = ["version":1,"formats":formats,"chunkBytes":4,"maxBatch":1,"freeBytes":1024,"maxBytes":1024]
        if fileTime { video["fileTime"] = true }
        self.video = video
    }
    func field(_ name: String) -> [String:String] {
        Dictionary(uniqueKeysWithValues: said.map { ($0["name"] as! String,$0[name].map { "\($0)" } ?? "") })
    }
    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        func reply(_ fields: [String:Any], _ code: Int = 200) throws -> (Data, Int) {
            (try JSONSerialization.data(withJSONObject:fields),code)
        }
        switch request.url!.path {
        case "/api/import/info":
            return try reply(["contract":2,"album":"Example","members":[],"knownDetails":true,"video":video])
        case "/api/import/known": return try reply(["known":[],"older":[],"refused":[]])
        case "/api/import/batches": return try reply(["id":String(format:"%032x",said.count + 1)],201)
        default:
            said.append(try JSONSerialization.jsonObject(with:request.httpBody!) as! [String:Any])
            return try reply(["code":"size"],400)
        }
    }
}

/// The start of an AVI: `first` frames in the header of the file, and all of them in the header of the pictures.
private func avi(frames: Int, first: Int? = nil, list: Bool = true) -> Data {
    func number(_ value: Int) -> Data { Data((0..<4).map { UInt8(value >> (8 * $0) & 255) }) }
    func part(_ name: String, _ body: Data) -> Data { Data(name.utf8) + number(body.count) + body }
    func numbers(_ values: [Int]) -> Data { values.reduce(Data()) { $0 + number($1) } }
    let head = part("avih",numbers([40_000,0,0,0,first ?? frames] + Array(repeating:0,count:9)))
    let pictures = part("strh",Data("vidsMJPG".utf8) + numbers([0,0,0,1,25,0,frames,0,0,0,0,0]))
    let lists = part("LIST",Data("hdrl".utf8) + head + part("LIST",Data("strl".utf8) + pictures))
    return part("RIFF",Data("AVI ".utf8) + (list ? lists : Data()) + part("JUNK",Data([1,2,3])) + Data([0]) + part("LIST",Data("movi".utf8) + number(frames)))
}

/// Old formats go only to an album that names them, and what the app does not know is said and not guessed.
func checkOldVideos() async throws {
    let fm = FileManager.default
    let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString), folder = base.appendingPathComponent("Old films")
    try fm.createDirectory(at:folder,withIntermediateDirectories:true)
    defer { try? fm.removeItem(at:base) }
    let old = ["3gp","3g2","avi","divx","wmv","asf","mpg","mpeg","mts","m2ts","dv","mkv","webm"], three = ["mov","mp4","m4v"]
    let changed = Date(timeIntervalSince1970:1_100_000_000)
    func put(_ name: String, _ bytes: Data) throws {
        let file = folder.appendingPathComponent(name)
        try bytes.write(to:file)
        try fm.setAttributes([.modificationDate:changed],ofItemAtPath:file.path)
    }
    try await sampleMovie(folder.appendingPathComponent("walk.mov"))
    try put("beach.avi",avi(frames:250))
    try put("beach.jpg",Data([1]))                              // no Live Photo has an AVI
    try put("party.AVI",avi(frames:25 * 700,first:100))         // a file over 1 GB: its first header counts one part only
    try put("odd.avi",avi(frames:250,list:false))
    try put("tape.dv",Data("tape".utf8))
    try put("phone.3gp",Data("phone".utf8))
    try put("disc.vob",Data("disc".utf8))
    let huge = folder.appendingPathComponent("huge.mkv")
    fm.createFile(atPath:huge.path,contents:nil)
    let handle = try FileHandle(forWritingTo:huge)
    try handle.truncate(atOffset:4 * 1024 * 1024 * 1024 + 1)
    try handle.close()

    let now = OldAlbum(three + old,fileTime:true), before = OldAlbum(three,fileTime:false)
    let client = try AlbumClient("https://album.invalid") { try await now.exchange($0) }
    let earlier = try AlbumClient("https://album.invalid") { try await before.exchange($0) }
    let album = try await client.info(), past = try await earlier.info()
    let store = try HistoryFile(package:folder,root:base,photoFolder:true)
    var history = try store.load()
    try history.connect(client.address.url.absoluteString,album:album)
    history.policy.media = .videos
    history.policy.startDate = nil
    history.policy.endDate = nil
    try store.save(history)

    let source = TakeoutSource.photos(folder)
    let few = try await FileVideos.scan(source,history:history,album:past.video)
    precondition(few.clips.map(\.format) == ["mov"] && few.unreadable == 0 && few.tooLarge == 0)
    precondition(few.otherFormats == ["avi":3,"dv":1,"3gp":1,"vob":1,"mkv":1])
    let files = try await FileVideos.scan(source,history:history,album:album.video)
    precondition(files.clips.count == 6 && files.unreadable == 0 && files.tooLarge == 1 && files.otherFormats == ["vob":1])
    precondition(files.clips.filter { $0.format == "avi" }.compactMap(\.seconds).sorted() == [10,700])
    precondition(files.clips.filter { $0.seconds == nil }.map(\.format).sorted() == ["3gp","avi","dv"])
    precondition(files.clips.allSatisfy { $0.unsure && ($0.format == "mov" || ($0.taken == nil && $0.fileTime == changed)) })
    let again = try await FileVideos.scan(source,history:history,verifying:files)
    precondition(again.clips == files.clips)

    var preview = try await VideoPreview.check(files.clips,history:history,album:album,client:client,network:false)
    precondition(preview.ready.map(\.format).sorted() == ["avi","mov"] && preview.long == 1 && preview.noLength.count == 3 && preview.undated == 0)
    history.policy.longVideos = true
    history.policy.startDate = Date(timeIntervalSince1970:0)
    preview = try await VideoPreview.check(files.clips,history:history,album:album,client:client,network:false)
    precondition(preview.ready.map(\.format) == ["mov"] && preview.undated == 5)     // the last change is no date to choose by
    history.policy.startDate = nil
    preview = try await VideoPreview.check(files.clips,history:history,album:album,client:client,network:false)
    precondition(preview.ready.count == 6 && preview.noLength.isEmpty && preview.undated == 0)
    try store.save(history)

    let result = try await VideoTransfer(client:client,store:store,expected:album,update:{ _ in })
        .run(preview.ready.filter { $0.format != "avi" || $0.seconds == 700 },history:history,progress:TransferProgress(),
             validate:{ _ in },export:{ try files.export($0,to:$1) })
    let times = await now.field("fileTime"), lengths = await now.field("seconds"), dates = await now.field("taken")
    precondition(result.failed == 4 && Set(times.keys) == ["clip.mov","clip.avi","clip.dv","clip.3gp"])
    precondition(times["clip.dv"] == times["clip.avi"] && ISO8601DateFormatter().date(from:times["clip.dv"]!) == changed)
    precondition(lengths["clip.dv"] == "" && lengths["clip.avi"] == "700" && lengths["clip.mov"] == "1" && dates["clip.dv"] == "")
    // A film without the date of a camera has only the time in its header. The album reads that itself, as a date that may be wrong.
    precondition(dates["clip.mov"] == "" && times["clip.mov"] != "" && files.clips.first { $0.format == "mov" }?.taken != nil)
    let phone = base.appendingPathComponent("Phone")
    try fm.createDirectory(at:phone,withIntermediateDirectories:true)
    try await sampleMovie(phone.appendingPathComponent("walk.mov"),camera:"2004-11-09T12:33:20+0100")
    let dated = try await FileVideos.scan(.photos(phone),history:history,album:album.video)
    precondition(dated.clips.count == 1 && !dated.clips[0].unsure && dated.clips[0].taken == changed)
    // An album from before knows neither the field nor the formats.
    let undated = files.clips.filter { $0.format == "avi" }.map {
        Clip(id:$0.sourceID,revision:$0.revision,taken:nil,seconds:nil,bytes:$0.bytes,cloud:false,location:nil,format:"mp4",fileTime:$0.fileTime)
    }
    _ = try await VideoTransfer(client:earlier,store:store,expected:past,update:{ _ in })
        .run(Array(undated.prefix(1)),history:history,progress:TransferProgress(),validate:{ _ in },export:{ _,url in try Data([1]).write(to:url) })
    let unknown = await before.said
    precondition(unknown.count == 1 && unknown[0]["fileTime"] == nil && unknown[0]["seconds"] == nil)

    // In a Takeout the details give the date, and the time of the file is the time of the export.
    let parts = ["old-001.zip","old-002.zip"].map { base.appendingPathComponent($0) }, name = "Takeout/Google Photos/beach.avi"
    try sampleZip(name,avi(frames:250)).write(to:parts[0])
    try sampleZip(name + ".json",Data(#"{"title":"beach.avi","photoTakenTime":{"timestamp":"1100000000"}}"#.utf8)).write(to:parts[1])
    let takeout = try HistoryFile(package:folder,root:base,takeout:true).load()
    let packed = try await FileVideos.scan(.archives(parts),history:takeout,album:album.video)
    precondition(packed.clips.count == 1 && packed.clips[0].seconds == 10 && packed.clips[0].taken == changed && !packed.clips[0].unsure && packed.clips[0].fileTime == nil)
    let copy = base.appendingPathComponent("copy.avi")
    try packed.export(packed.clips[0],to:copy)
    let copied = try Data(contentsOf:copy)
    precondition(copied == avi(frames:250))
    try sampleZip(name + ".json",Data(#"{"title":"beach.avi","trashed":true}"#.utf8)).write(to:parts[1])
    let trashed = try await FileVideos.scan(.archives(parts),history:takeout,album:album.video)
    precondition(trashed.clips.isEmpty && trashed.otherFormats.isEmpty)
    print("Old formats, unknown lengths, the time of the file and albums from before passed")
}
