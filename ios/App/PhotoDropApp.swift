import SwiftUI
import UniformTypeIdentifiers

@main
struct PhotoDropApp: App {
    @StateObject private var queue = SendQueue()
    @StateObject private var settings = LinkSettings()

    init() {
        // Test hook: `-dropLink <link>` on the command line sets the computer's link.
        let args = ProcessInfo.processInfo.arguments
        if let i = args.firstIndex(of: "-dropLink"), i + 1 < args.count, let url = DropConfig.normalise(args[i + 1]) {
            DropConfig.link = url
        }
    }

    var body: some Scene {
        WindowGroup {
            Group {
                if settings.link == nil {
                    SetupView(settings: settings)
                } else {
                    ContentView(queue: queue, settings: settings)
                }
            }
            // "Open in Photo Drop" from Files, Mail and other apps.
            .onOpenURL { url in
                guard url.isFileURL else {
                    // photodrop links pasted as text arrive here too on some apps.
                    if let link = DropConfig.normalise(url.absoluteString) { settings.save(link) }
                    return
                }
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                let type = UTType(filenameExtension: url.pathExtension)
                guard let name = DropFiles.uploadName(original: url.lastPathComponent, type: type) else {
                    queue.fail(queue.reserve(url.lastPathComponent), "Not a photo or video the computer takes.")
                    return
                }
                if url.path.contains("/Inbox/") {
                    // iOS hands us a copy in our Inbox folder; it is removed after sending.
                    queue.add(PreparedFile(url: url, name: name, cleanup: url))
                } else {
                    // Someone else's file: copy it while we may read it.
                    do {
                        let dest = try ItemLoader.tempFolder().appendingPathComponent(name)
                        try FileManager.default.copyItem(at: url, to: dest)
                        queue.add(.temp(dest, name: name))
                    } catch {
                        queue.fail(queue.reserve(name), "Could not read this file.")
                    }
                }
            }
        }
    }
}

/// The saved link, observable so the screens switch when it changes.
@MainActor
final class LinkSettings: ObservableObject {
    @Published private(set) var link: URL? = DropConfig.link

    func save(_ url: URL) {
        DropConfig.link = url
        link = url
    }

    func forget() {
        DropConfig.link = nil
        link = nil
    }
}
