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
    try await checkUnlinkedComparison()
    try await checkNewMembers()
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

private actor MemberWire {
    let discovery = Data(#"{"contract":2,"album":"Example","members":[],"albumId":"one","generation":2,"catalogRevision":8,"pageSize":2000,"updateModes":["names"],"update":1,"createMembers":true}"#.utf8)
    var added = false
    var actions = [String]()
    func exchange(_ request: URLRequest) throws -> (Data,Int) {
        let path = request.url!.path
        let people = [["name":"Sky","group":"friends","kind":"person","id":"m","aliases":[]] as [String:Any]]
        if path == "/api/import/info" {
            if !added { return (discovery,200) }
            var json = try JSONSerialization.jsonObject(with: discovery) as! [String:Any]
            json["members"] = people
            return (try JSONSerialization.data(withJSONObject: json),200)
        }
        precondition(request.value(forHTTPHeaderField:"Origin") == "https://album.invalid")
        actions.append(path)
        let bytes = request.httpBody!
        let body = try JSONSerialization.jsonObject(with:bytes) as! [String:Any]
        switch path {
        case "/api/admin/login": precondition(body["password"] as? String == "fixture-only")
        case "/api/admin/logout": precondition(body.isEmpty)
        case "/api/admin/import/members":
            let items = body["members"] as! [[String:String]]
            precondition(items.count == 1 && items[0]["sourceKey"]?.count == 64 && items[0]["group"] == "friends")
            precondition(body["albumId"] as? String == "one" && body["generation"] as? Int == 2)
            for excluded in ["fixture-only","private-library","private-card"] {
                precondition(!String(decoding: bytes, as: UTF8.self).contains(excluded))
            }
            added = true
            return (try JSONSerialization.data(withJSONObject:["members":people]),200)
        default: preconditionFailure("A sign-in must never send a photo")
        }
        return (Data(#"{"ok":true}"#.utf8),200)
    }
}

private func checkNewMembers() async throws {
    let wire = MemberWire()
    let album = try JSONDecoder().decode(AlbumInfo.self,from:wire.discovery)
    let review = try NameReview(address:"https://album.invalid", album:album) { try await wire.exchange($0) }
    let card = Person(id:"private-card",name:"Sky")
    let pet = Person(id:"pet",name:"Pebble",pet:true)
    let other = Person(id:"other",name:"River")
    let unnamed = Person(id:"unknown",name:"",unnamed:true)
    let excluded = Person(id:"excluded",name:"Breeze")
    let linked = Person(id:"linked",name:"Pine")
    let cards = [card,pet,other,unnamed,excluded,linked]
    var policy = Policy()
    policy.rules = ["private-card":.include,"pet":.include,"other":.withOthers,
                    "unknown":.include,"excluded":.exclude,"linked":.include]
    policy.aliases["linked"] = "existing"
    let legacy = try JSONEncoder().encode(policy)
    precondition(!String(decoding: legacy,as: UTF8.self).contains("requestedGroups"))
    policy = try JSONDecoder().decode(Policy.self,from:legacy)
    precondition(cards.allSatisfy { policy.requestedGroup(for:$0) == nil })
    do {
        _ = try policy.memberRequests(for:[card], library:"private-library")
        preconditionFailure("An unmatched name is not consent")
    } catch TransferError.disabled {}
    let none = await wire.actions
    precondition(none.isEmpty)
    policy.requestMember(card,group:"friends")
    policy.requestAllUndecided(cards)
    let groups = cards.map { policy.requestedGroup(for:$0) }
    precondition(groups == ["friends","pets","family",nil,nil,nil])
    let restored = try JSONDecoder().decode(Policy.self,from:JSONEncoder().encode(policy))
    precondition(restored == policy)
    let approved = try restored.memberRequests(for:[card,pet,other],library:"private-library")
    precondition(approved.map { $0.group } == ["friends","pets","family"])
    policy.rules[pet.id] = .exclude
    policy.rules[pet.id] = .include
    policy.forgetMemberChoice(other.id)
    precondition(policy.requestedGroup(for:pet) == nil && policy.requestedGroup(for:other) == nil)
    do {
        _ = try policy.memberRequests(for:[card,other],library:"private-library")
        preconditionFailure("Never send a partial decision")
    } catch TransferError.disabled {}
    let proposal = try policy.memberRequests(for:[card],library:"private-library")[0]
    precondition((try? NewMember(card:card,group:"pets",library:"private-library")) == nil)
    do { _ = try await review.addMembers([proposal]); fatalError() } catch TransferError.disabled {}
    try await review.login(name:"test",password:"fixture-only")
    do { _ = try await review.addMembers([proposal,proposal]); fatalError() } catch TransferError.disabled {}
    let (fresh, members) = try await review.addMembers([proposal])
    precondition(fresh.members == members && members.first?.name == "Sky")
    await review.close()
    let actions = await wire.actions
    precondition(actions == ["/api/admin/login","/api/admin/import/members","/api/admin/logout"])
    do { _ = try await review.addMembers([proposal]); fatalError() } catch TransferError.disabled {}
}

// The very first Check this album runs before a single member has been created.
private func checkUnlinkedComparison() async throws {
    var history = History()
    history.connect("https://empty.invalid")
    history.policy.rules = ["card": .include, "other": .exclude]
    var shot = Shot(id: "frame/L0/001", cards: ["card"])
    shot.date = Date(timeIntervalSince1970: 1_700_000_000)
    shot.revision = Date(timeIntervalSince1970: 1_700_000_000.125)
    let client = try AlbumClient(history.address) { request in
        precondition(request.url?.path == "/api/import/known")
        let json = try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:Any]
        precondition(Set(json.keys) == ["source","library","photos"])
        let rows = json["photos"] as! [[String:String]]
        precondition(rows == [["id":"frame/L0/001", "rev":"2023-11-14T22:13:20.125Z"]])
        return (Data(#"{"known":["frame/L0/001"]}"#.utf8), 200)
    }
    let comparison = try await LibraryComparison.check([shot], history: history, client: client)
    precondition(comparison.count(at: history.address) == 1 && history.policy.aliases.isEmpty)
    shot.cards.insert("other")
    do {
        _ = try await LibraryComparison.check([shot], history: history, client: client)
        fatalError("Compared a photo with a Keep out card")
    } catch TransferError.changed {}
}
