import SwiftUI
import UIKit

/// "Photo Drop" in the share sheet: sends the shared photos and videos to the computer.
final class ShareViewController: UIViewController {
    private let queue = SendQueue()

    override func viewDidLoad() {
        super.viewDidLoad()
        ItemLoader.sweepOldCopies()
        let host = UIHostingController(rootView: ShareView(queue: queue, hasLink: DropConfig.link != nil,
                                                           close: { [weak self] in self?.close() }))
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
        if DropConfig.link != nil { start() }
    }

    private func start() {
        let providers = (extensionContext?.inputItems as? [NSExtensionItem] ?? [])
            .flatMap { $0.attachments ?? [] }
        for (n, provider) in providers.enumerated() {
            let id = queue.reserve(provider.suggestedName ?? "Item \(n + 1)")
            Task { @MainActor in
                do {
                    queue.ready(id, try await ItemLoader.load(provider))
                } catch {
                    queue.fail(id, error.localizedDescription)
                }
            }
        }
    }

    private var closed = false

    /// Done, Cancel and the auto-close can all fire; finish the request only once.
    private func close() {
        guard !closed else { return }
        closed = true
        extensionContext?.completeRequest(returningItems: nil)
    }
}

struct ShareView: View {
    @ObservedObject var queue: SendQueue
    let hasLink: Bool
    let close: () -> Void

    var body: some View {
        NavigationStack {
            List {
                if !hasLink {
                    Section {
                        Label("Open the Photo Drop app once and scan the QR code on your computer. Then share again.",
                              systemImage: "qrcode.viewfinder")
                    }
                } else {
                    Section {
                        SendListView(queue: queue)
                    } footer: {
                        Text(summary)
                    }
                }
            }
            .navigationTitle("Photo Drop")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(queue.isBusy ? "Cancel" : "Done", action: close)
                }
            }
            .onChange(of: queue.isBusy) { _, busy in
                // Everything arrived: close by itself after a moment.
                if !busy, queue.failedCount == 0, queue.savedCount > 0 {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.2, execute: close)
                }
            }
        }
    }

    private var summary: String {
        if queue.isBusy { return "Keep this open until every item is on your computer." }
        if queue.failedCount > 0 { return "\(queue.savedCount) sent, \(queue.failedCount) not sent." }
        return "All sent to your computer."
    }
}
