import Foundation
import Security
import UniformTypeIdentifiers

/// The computer's Photo Drop link, kept in a keychain item that the app and the Share
/// extension share. Both carry the same keychain-access-groups entitlement
/// ("<TeamID>.au.com.alienwebdesign.photodrop.shared"), and it is the first (default)
/// group, so the item is written there and found there without naming the team.
/// (Keychain sharing inside one team needs no setup on the Apple account; an App Group did.)
enum DropConfig {
    private static let service = "au.com.alienwebdesign.photodrop"
    private static let account = "dropLink"

    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }

    static var link: URL? {
        get {
            var q = query
            q[kSecReturnData as String] = true
            q[kSecMatchLimit as String] = kSecMatchLimitOne
            var out: CFTypeRef?
            guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess,
                  let data = out as? Data else { return nil }
            return normalise(String(decoding: data, as: UTF8.self))
        }
        set {
            SecItemDelete(query as CFDictionary)
            guard let value = newValue?.absoluteString else { return }
            var q = query
            q[kSecValueData as String] = Data(value.utf8)
            q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
            SecItemAdd(q as CFDictionary, nil)
        }
    }

    /// Accept what the computer shows ("http://192.168.3.250:8790/AbCd/"), with or without
    /// the trailing slash, extra spaces, or text around it. Returns http://host:port/key/ .
    static func normalise(_ raw: String) -> URL? {
        guard let range = raw.range(of: #"https?://[^\s"'<>]+"#, options: .regularExpression),
              var parts = URLComponents(string: String(raw[range])),
              let scheme = parts.scheme?.lowercased(), scheme == "http" || scheme == "https",
              let host = parts.host, !host.isEmpty else { return nil }
        let segments = parts.path.split(separator: "/").map(String.init)
        guard let key = segments.first, !key.isEmpty else { return nil }
        parts.path = "/\(key)/"
        parts.query = nil
        parts.fragment = nil
        return parts.url
    }
}

/// File kinds the computer accepts (same list as server.py ALLOWED).
enum DropFiles {
    static let allowed: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "avif", "webp", "gif", "bmp",
                                       "tif", "tiff", "dng", "jxl",
                                       "mp4", "m4v", "mov", "3gp", "3g2", "webm", "mkv", "avi"]
    static let maxBytes: Int64 = 200 * 1024 * 1024

    /// A name the computer will accept: the original name when its extension is a photo or
    /// video kind, else `fallbackStem` plus the extension for `type`.
    static func uploadName(original: String?, type: UTType?, fallbackStem: String = "photo") -> String? {
        if let original, !original.isEmpty {
            let ext = (original as NSString).pathExtension.lowercased()
            if allowed.contains(ext) {
                return ((original as NSString).deletingPathExtension) + "." + ext
            }
        }
        guard let ext = type?.preferredFilenameExtension?.lowercased(), allowed.contains(ext) else { return nil }
        var stem = fallbackStem
        if let original, !original.isEmpty {
            let s = (original as NSString).deletingPathExtension
            if !s.isEmpty { stem = s }
        }
        return stem + "." + ext
    }
}

extension DropFiles {
    /// The name for a shared item. The sharing app's `suggestedName` is the real name
    /// ("IMG_2865", "IMG_2865.HEIC"); the file iOS hands over is often a generic copy
    /// ("JPEG image.jpeg"), so its name is used only when there is no suggestion.
    static func shareName(suggested: String?, file: URL, type: UTType) -> String? {
        guard let s = suggested?.trimmingCharacters(in: .whitespaces), !s.isEmpty else {
            return uploadName(original: file.lastPathComponent, type: type)
        }
        if allowed.contains((s as NSString).pathExtension.lowercased()) {
            return uploadName(original: s, type: type)
        }
        let fileExt = file.pathExtension.lowercased()
        if allowed.contains(fileExt) { return s + "." + fileExt }
        guard let ext = type.preferredFilenameExtension?.lowercased(), allowed.contains(ext) else { return nil }
        return s + "." + ext
    }
}

struct DropError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

/// Talks to the Photo Drop app on the computer: GET <link>ping and POST <link>upload?name=.
final class DropClient {
    let base: URL
    private let session: URLSession

    /// One session for the whole process, so status checks and uploads never pile up sessions.
    private static let shared: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 60
        c.timeoutIntervalForResource = 30 * 60
        c.waitsForConnectivity = false
        return URLSession(configuration: c)
    }()

    init(base: URL) {
        self.base = base
        session = DropClient.shared
    }

    /// Returns the computer's version text ("photodrop 1.2.1").
    func ping() async throws -> String {
        var req = URLRequest(url: base.appendingPathComponent("ping"))
        req.timeoutInterval = 8
        let (data, resp) = try await perform { try await self.session.data(for: req) }
        let text = String(decoding: data, as: UTF8.self)
        guard (resp as? HTTPURLResponse)?.statusCode == 200, text.hasPrefix("photodrop") else {
            throw DropError(message: "That link does not open Photo Drop. Scan the QR code on your computer again.")
        }
        return text
    }

    /// Sends one file. Returns the name the computer saved it as.
    func upload(file: URL, name: String, progress: @escaping (Double) -> Void) async throws -> String {
        let size = (try? FileManager.default.attributesOfItem(atPath: file.path)[.size] as? NSNumber)?.int64Value ?? 0
        if size == 0 { throw DropError(message: "The file is empty.") }
        if size > DropFiles.maxBytes { throw DropError(message: "Bigger than 200 MB. Photo Drop takes up to 200 MB a file.") }
        // Encode every character but letters and digits: URLComponents leaves '+' as is, and the
        // server reads '+' as a space.
        var safe = CharacterSet.alphanumerics.intersection(CharacterSet(charactersIn: Unicode.Scalar(0)..<Unicode.Scalar(128)))
        safe.insert(charactersIn: "-._~")
        guard let encoded = name.addingPercentEncoding(withAllowedCharacters: safe),
              let url = URL(string: base.appendingPathComponent("upload").absoluteString + "?name=" + encoded) else {
            throw DropError(message: "Bad file name.")
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        let (data, resp) = try await perform {
            try await self.session.upload(for: req, fromFile: file, delegate: ProgressRelay(progress))
        }
        let text = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        guard code == 200, text.hasPrefix("saved ") else {
            if code == 404 { throw DropError(message: "The computer did not accept this link. Scan the QR code again.") }
            throw DropError(message: text.isEmpty ? "The computer answered \(code)." : text)
        }
        progress(1)
        // "saved <name> <bytes>"
        let body = text.dropFirst("saved ".count)
        if let space = body.lastIndex(of: " ") { return String(body[..<space]) }
        return String(body)
    }

    private func perform<T>(_ work: () async throws -> T) async throws -> T {
        do {
            return try await work()
        } catch let e as URLError {
            switch e.code {
            case .cannotConnectToHost, .timedOut, .networkConnectionLost, .cannotFindHost, .notConnectedToInternet:
                throw DropError(message: "Cannot reach the computer. Check Photo Drop is open there and this phone is on the same Wi-Fi.")
            default:
                throw DropError(message: e.localizedDescription)
            }
        }
    }
}

/// Per-task delegate that reports upload progress.
private final class ProgressRelay: NSObject, URLSessionTaskDelegate {
    let report: (Double) -> Void
    init(_ report: @escaping (Double) -> Void) { self.report = report }
    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        guard totalBytesExpectedToSend > 0 else { return }
        report(min(0.99, Double(totalBytesSent) / Double(totalBytesExpectedToSend)))
    }
}
