import SwiftUI
import UniformTypeIdentifiers

@main
struct PhotoDropApp: App {
    @StateObject private var queue = SendQueue()
    @StateObject private var settings = LinkSettings()

    init() {
        ItemLoader.sweepOldCopies()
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
            // Files that came in before setup are sent once the link is saved.
            .onChange(of: settings.link) { _, _ in queue.resume() }
            // "Open in Photo Drop" from Files, Mail and other apps.
            .onOpenURL { url in
                guard url.isFileURL else { return }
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
                        queue.add(try ItemLoader.copy(url, name: name))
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
