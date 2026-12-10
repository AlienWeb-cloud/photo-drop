import Foundation
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// One file on its way to the computer.
struct SendItem: Identifiable, Equatable {
    enum State: Equatable {
        case preparing
        case waiting
        case sending(Double)
        case saved(String)
        case failed(String)
    }
    let id = UUID()
    var name: String
    var state: State
}

/// A file ready to send. `cleanup` is this app's own copy (its temp folder, or the
/// Inbox copy iOS makes for "Open in"), removed once the send ends; nil = leave it.
struct PreparedFile {
    let url: URL
    let name: String
    let cleanup: URL?

    /// A copy in its own temp folder: the whole folder goes after sending.
    static func temp(_ url: URL, name: String) -> PreparedFile {
        PreparedFile(url: url, name: name, cleanup: url.deletingLastPathComponent())
    }
}

/// Sends files one at a time, in the order they were added, and shows each one's state.
@MainActor
final class SendQueue: ObservableObject {
    @Published private(set) var items: [SendItem] = []
    private var pending: [(UUID, PreparedFile)] = []
    private var running = false

    var isBusy: Bool { items.contains { if case .saved = $0.state { return false }; if case .failed = $0.state { return false }; return true } }
    var savedCount: Int { items.filter { if case .saved = $0.state { return true }; return false }.count }
    var failedCount: Int { items.filter { if case .failed = $0.state { return true }; return false }.count }

    /// Adds a row now (shown as "preparing") and returns its id; call `ready` or `fail` later.
    func reserve(_ name: String) -> UUID {
        let item = SendItem(name: name, state: .preparing)
        items.insert(item, at: 0)
        return item.id
    }

    func ready(_ id: UUID, _ file: PreparedFile) {
        update(id) { $0.name = file.name; $0.state = .waiting }
        pending.append((id, file))
        pump()
    }

    func fail(_ id: UUID, _ message: String) {
        update(id) { $0.state = .failed(message) }
    }

    func add(_ file: PreparedFile) {
        ready(reserve(file.name), file)
    }

    func clearFinished() {
        items.removeAll { if case .saved = $0.state { return true }; if case .failed = $0.state { return true }; return false }
    }

    private func update(_ id: UUID, _ change: (inout SendItem) -> Void) {
        if let i = items.firstIndex(where: { $0.id == id }) { change(&items[i]) }
    }

    /// Starts sending again; call when the link is saved. Files that arrived before setup
    /// (e.g. "Open in Photo Drop" on first use) wait for it instead of failing.
    func resume() { pump() }

    private func pump() {
        guard !running, !pending.isEmpty, let link = DropConfig.link else { return }
        running = true
        let (id, file) = pending.removeFirst()
        Task {
            defer {
                if let c = file.cleanup { try? FileManager.default.removeItem(at: c) }
                running = false
                pump()
            }
            update(id) { $0.state = .sending(0) }
            do {
                let saved = try await DropClient(base: link).upload(file: file.url, name: file.name) { p in
                    Task { @MainActor in
                        self.update(id) { if case .sending = $0.state { $0.state = .sending(p) } }
                    }
                }
                update(id) { $0.state = .saved(saved) }
            } catch {
                update(id) { $0.state = .failed(error.localizedDescription) }
            }
        }
    }
}

/// Turns share-sheet items into files the computer accepts.
enum ItemLoader {
    /// The photo or video type this provider offers, preferring the original format
    /// (HEIC, MOV) over converted ones.
    static func mediaType(of provider: NSItemProvider) -> UTType? {
        let types = provider.registeredTypeIdentifiers.compactMap(UTType.init)
        if let movie = types.first(where: { $0.conforms(to: .movie) }) { return movie }
        let images = types.filter { $0.conforms(to: .image) && $0 != .livePhoto }
        return images.first(where: { DropFiles.allowed.contains($0.preferredFilenameExtension?.lowercased() ?? "") })
            ?? images.first
            ?? (provider.canLoadObject(ofClass: UIImage.self) ? .jpeg : nil)
    }

    /// Copies the provider's file into our temp folder. Throws DropError on failure.
    static func load(_ provider: NSItemProvider) async throws -> PreparedFile {
        guard let type = mediaType(of: provider) else {
            throw DropError(message: "Not a photo or video.")
        }
        if provider.hasItemConformingToTypeIdentifier(type.identifier) {
            if let file = try? await copyFile(provider, type) { return file }
            if let file = try? await copyData(provider, type) { return file }
        }
        // Some apps share only an in-memory picture.
        if provider.canLoadObject(ofClass: UIImage.self),
           let image = try await loadImage(provider),
           let data = image.jpegData(compressionQuality: 0.92) {
            let name = DropFiles.uploadName(original: provider.suggestedName, type: .jpeg) ?? "photo.jpg"
            return try write(data, name: name)
        }
        throw DropError(message: "Could not read this item.")
    }

    private static func copyFile(_ provider: NSItemProvider, _ type: UTType) async throws -> PreparedFile {
        let suggested = provider.suggestedName
        return try await withCheckedThrowingContinuation { cont in
            _ = provider.loadFileRepresentation(forTypeIdentifier: type.identifier) { url, error in
                // The url is only valid inside this callback: copy it now.
                guard let url else { return cont.resume(throwing: error ?? DropError(message: "No file.")) }
                guard let name = DropFiles.uploadName(original: url.lastPathComponent, type: type)
                        ?? DropFiles.uploadName(original: suggested, type: type) else {
                    return cont.resume(throwing: DropError(message: "Not a photo or video the computer takes."))
                }
                do {
                    cont.resume(returning: try copy(url, name: name))
                } catch {
                    cont.resume(throwing: error)
                }
            }
        }
    }

    private static func copyData(_ provider: NSItemProvider, _ type: UTType) async throws -> PreparedFile {
        let data: Data = try await withCheckedThrowingContinuation { cont in
            _ = provider.loadDataRepresentation(forTypeIdentifier: type.identifier) { data, error in
                if let data { cont.resume(returning: data) } else { cont.resume(throwing: error ?? DropError(message: "No data.")) }
            }
        }
        guard let name = DropFiles.uploadName(original: provider.suggestedName, type: type) else {
            throw DropError(message: "Not a photo or video the computer takes.")
        }
        return try write(data, name: name)
    }

    private static func loadImage(_ provider: NSItemProvider) async throws -> UIImage? {
        try await withCheckedThrowingContinuation { cont in
            _ = provider.loadObject(ofClass: UIImage.self) { obj, error in
                if let error { cont.resume(throwing: error) } else { cont.resume(returning: obj as? UIImage) }
            }
        }
    }

    /// A new, empty folder of our own under the temporary directory, one per file, so two
    /// files with the same name never collide.
    static func tempFolder() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("PhotoDrop", isDirectory: true)
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    static func write(_ data: Data, name: String) throws -> PreparedFile {
        let dir = try tempFolder()
        do {
            try data.write(to: dir.appendingPathComponent(name))
        } catch {
            try? FileManager.default.removeItem(at: dir)
            throw error
        }
        return .temp(dir.appendingPathComponent(name), name: name)
    }

    /// Copies a file into a new temp folder of our own (removed again if the copy fails).
    static func copy(_ source: URL, name: String) throws -> PreparedFile {
        let dir = try tempFolder()
        do {
            try FileManager.default.copyItem(at: source, to: dir.appendingPathComponent(name))
        } catch {
            try? FileManager.default.removeItem(at: dir)
            throw error
        }
        return .temp(dir.appendingPathComponent(name), name: name)
    }

    /// Removes our temp copies left by a send that never finished (the share sheet was
    /// cancelled or the app was closed). Only folders older than a day, so nothing in use.
    static func sweepOldCopies() {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("PhotoDrop", isDirectory: true)
        let cutoff = Date().addingTimeInterval(-24 * 3600)
        let dirs = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.creationDateKey])) ?? []
        for dir in dirs {
            let made = (try? dir.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? Date()
            if made < cutoff { try? FileManager.default.removeItem(at: dir) }
        }
    }
}
