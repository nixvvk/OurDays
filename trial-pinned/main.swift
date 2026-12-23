import Foundation
import CryptoKit
import CommonCrypto
final class Pin: NSObject, URLSessionTaskDelegate {
  let pin: String; init(_ p: String) { pin = p }
  func urlSession(_ s: URLSession, task: URLSessionTask, willPerformHTTPRedirection r: HTTPURLResponse, newRequest: URLRequest) async -> URLRequest? { nil }
  func urlSession(_ s: URLSession, task: URLSessionTask, didReceive c: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
    guard c.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust, let t = c.protectionSpace.serverTrust,
      let leaf = (SecTrustCopyCertificateChain(t) as? [SecCertificate])?.first else { return (.cancelAuthenticationChallenge, nil) }
    let h = SHA256.hash(data: SecCertificateCopyData(leaf) as Data).map { String(format: "%02x", $0) }.joined()
    return h == pin ? (.useCredential, URLCredential(trust: t)) : (.cancelAuthenticationChallenge, nil)
  }
}
let a = CommandLine.arguments; let host = a[1]
let info = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: a[2]))) as! [String: [String: Any]]
let port = info["album"]!["port"] as! Int, pin = info["album"]!["pin"] as! String, other = info["other"]!["port"] as! Int
let session = URLSession(configuration: .ephemeral)
func go(_ what: String, _ port: Int, _ path: String = "/x", pin p: String? = nil, bytes: Int = 0) async {
  var r = URLRequest(url: URL(string: "https://\(host):\(port)\(path)")!); r.timeoutInterval = 20
  r.setValue("Bearer trial", forHTTPHeaderField: "Authorization")
  let start = Date()
  do {
    let d: Data, q: URLResponse
    let del = p.map { Pin($0) }
    if bytes > 0 {
      r.httpMethod = "POST"
      let f = FileManager.default.temporaryDirectory.appendingPathComponent("trial.bin"); try Data(count: bytes).write(to: f)
      (d, q) = try await session.upload(for: r, fromFile: f, delegate: del); try? FileManager.default.removeItem(at: f)
    } else { (d, q) = try await session.data(for: r, delegate: del) }
    print(what, "->", (q as! HTTPURLResponse).statusCode, String(decoding: d, as: UTF8.self), String(format: "%.2fs", Date().timeIntervalSince(start)))
  } catch { let e = error as NSError; print(what, "-> refused", e.domain, e.code) }
}
await go("no pin", port)
await go("wrong certificate", other, pin: pin)
await go("right pin", port, pin: pin)
await go("wrong certificate again", other, pin: pin)
await go("redirect", port, "/away", pin: pin)
await go("500 MB", port, pin: pin, bytes: 500_000_000)
var out = [UInt8](repeating: 0, count: 32); let salt = [UInt8](repeating: 7, count: 32); let t = Date()
CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), "123456789012", 12, salt, 32, CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), 600_000, &out, 32)
print("pbkdf2 600000", out.prefix(4).map { String(format: "%02x", $0) }.joined(), String(format: "%.2fs", Date().timeIntervalSince(t)))
