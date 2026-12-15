import AlbumCore
import Foundation

private actor NameWire {
    let discovery = Data(#"{"contract":2,"album":"Example","members":[{"id":"a","kind":"person","name":"Ivy","aliases":[]}],"albumId":"one","generation":2,"catalogRevision":8,"pageSize":2000,"updateModes":["names","exact"],"update":1}"#.utf8)
    var first: Data?
    var calls = 0, imageCalls = 0, imageBytes = 0
    var receipt: [String:Any] = [:]
    func exchange(_ request: URLRequest) throws -> (Data,Int) {
        calls += 1
        let path = request.url!.path
        if path == "/api/import/info" { return (discovery,200) }
        precondition(request.value(forHTTPHeaderField:"Origin") == "https://album.invalid")
        let bytes = request.httpBody!
        let body = try JSONSerialization.jsonObject(with:bytes) as! [String:Any]
        var answer: [String:Any] = ["ok":true]
        switch path {
        case "/api/admin/login", "/api/admin/logout": break
        case "/api/admin/import/update/preview":
            let photos = body["photos"] as! [[String:Any]]
            precondition(photos.count == 10 && photos.allSatisfy { ($0["sha"] as? String)?.count == 64 })
            precondition(!String(decoding: bytes, as: UTF8.self).contains("excluded"))
            var results = [[String:Any]]()
            for i in photos.indices {
                if i < 6 { results.append(["index":i,"status":"add","members":["a"],"ref":"r\(i)","link":true]) }
                else { results.append(["index":i,"status":"unverified"]) }
            }
            answer = ["results":results,"token":"page"]
        case "/api/admin/import/update/apply":
            precondition((body["refs"] as? [String])?.count == 6)
            if first == nil { first = bytes; throw TransferError.connection }
            precondition(first == bytes)
            receipt = ["operation":body["operation"]!,"photos":6,"names":6,"links":6]
            answer = receipt
        case "/api/admin/import/update/history": answer = ["operations":[receipt]]
        case "/api/admin/import/update/undo":
            precondition(body["operation"] as? String == receipt["operation"] as? String)
            answer = ["undone":true]
        default:
            imageCalls += 1
            imageBytes += bytes.count
            throw TransferError.contract
        }
        return try (JSONSerialization.data(withJSONObject:answer),200)
    }
    func checked() {
        precondition(calls == 9 && imageCalls == 0 && imageBytes == 0)
        print("Names review, 3 excluded, 6 matches, 4 unverified, interrupted approval, retry and Undo. Zero image calls or bytes.")
    }
}

func checkNameReview(_ sample: Shot) async throws {
    let wire = NameWire(), address = "https://album.invalid"
    let album = try JSONDecoder().decode(AlbumInfo.self,from:wire.discovery)
    do { _ = try NameReview(address:"http://127.0.0.1",album:album); fatalError() } catch TransferError.disabled {}
    let review = try NameReview(address:address,album:album) { try await wire.exchange($0) }
    var history = History()
    try history.connect(address,album:album)
    history.policy.rules = ["A":.include,"B":.exclude]
    history.policy.aliases = ["A":"a"]
    var candidates = [Shot]()
    for i in 0..<13 {
        var shot = sample
        shot.id = i<10 ? "picture-\(i)" : "excluded-\(i)"
        if i>=10 { shot.cards.insert("B") }
        candidates.append(shot)
    }
    try await review.login(name:"Example",password:"fixture")
    let shots = candidates.filter { history.policy.evaluate($0) == .ready }
    let page = try await review.preview(shots,history:history,local:{ _ in Data([1,2]) },verify:{})
    let refs = Set(page.results.compactMap(\.ref))
    do { _ = try await review.approve(refs,verify:{}); fatalError() } catch TransferError.connection {}
    let receipt = try await review.retry(verify:{})
    let log = try await review.history()
    precondition(log.first?.operation == receipt.operation)
    try await review.undo(receipt.operation)
    await review.close()
    await wire.checked()
}
